"""领取与写回事务分离。每个节点独立计量，重放事件不重新发出请求。"""

import logging
from datetime import timedelta
from uuid import uuid4

from django.db.models import Case, Count, Max, OuterRef, Subquery, When
from django.db.models.functions import Greatest
from django.utils.timezone import now

from adapters import provider
from common.db import (
    SYSTEM,
    Problem,
    active,
    actor,
    add,
    branch,
    change,
    digest,
    encode,
    one,
    require,
    scope,
)
from common.model_settings import runtime_version
from domains import models as m
from domains import services as s
from domains.connections import locked_profiles, metering, permission, profile


def event(t, kind, body=None):
    seq = (m.TaskEvent.objects.filter(task_id=t.id).aggregate(n=Max("seq"))["n"] or 0) + 1
    add(
        m.TaskEvent,
        owner_id=t.owner_id,
        task_id=t.id,
        seq=seq,
        generation=t.generation,
        kind=kind,
        payload_ref=encode(body or {}),
    )
    if kind in ("failed", "completed", "uncertain", "awaiting_confirmation", "stale"):
        add(m.Notification, owner_id=t.owner_id, task_id=t.id, event_seq=seq)


def enqueue(t):
    add(
        m.Outbox,
        owner_id=t.owner_id,
        task_id=t.id,
        kind="execute",
        event_key=f"{t.id}:{t.generation}:{t.lock_version}",
        deliver_after=now(),
    )
    event(t, "queued")


AUTHOR_QUEUE_LIMIT = 20
AUTHOR_WORKER_LIMIT = 2


def lock_author(uid) -> None:
    # 与账号停用保持相同锁序。等待锁期间账号可能已停用。
    author = active(m.Account, pk=uid, account_kind="author").select_for_update(no_key=True).first()
    require(author is not None, 401, "session_expired", "请登录")


def check_queue_capacity(uid, *, extraction=False) -> bool:
    # 调用方持有作者锁。只有定稿附带的提取可登记为失败，不能派发。
    available = active(m.Task, owner_id=uid, status="queued").count() < AUTHOR_QUEUE_LIMIT
    require(
        available or extraction,
        429,
        "author_queue_limit",
        "待执行任务已达上限，请稍后重试",
    )
    return available


def submit(
    uid, params, kind, key, b=None, study=None, chapter=None, rev=None, *, expected_access=None
):
    params = params.copy()
    lock_author(uid)
    params["access_version"] = authorization(
        uid, b.project_id if b else None, params, lock_models=True
    )
    if expected_access is not None and expected_access != params["access_version"]:
        if study:
            raise Problem(409, "invalid_preview")
        if kind == "question":
            raise Problem(409, "stale_question")
        if kind in ("planning", "extract"):
            raise Problem(409, "target_changed")
        if kind == "analyze_history" or (kind == "review" and not chapter):
            raise Problem(409, "stale_preview")
        raise Problem(409, "stale_context")
    available = check_queue_capacity(uid, extraction=kind == "extract")
    t = add(
        m.Task,
        owner_id=uid,
        project_id=b.project_id if b else None,
        branch_id=b.id if b else None,
        scope="personal" if kind == "book_discussion" else ("project" if b else "study"),
        study_id=study,
        kind=kind,
        chapter_id=chapter,
        base_revision=rev,
        author_confirmed_at=now() if kind in ("write", "book_discussion") else None,
        flow_version_id=params.get("workflow_version_id"),
        idempotency_key=key,
        request_hash=digest(params),
        status="queued" if available else "failed",
        queue_reason="waiting_for_worker" if available else "author_queue_limit",
        input_refs=params,
        available_at=now(),
    )
    if available:
        enqueue(t)
    else:
        event(t, "failed", {"reason": t.queue_reason})
    return t


def binding_versions(uid, pid, refs: dict) -> list:
    """复核已冻结的版本本身。另存新版本不影响历史任务。"""
    nodes = [node for group in refs.get("plan", []) for node in group]
    if refs.get("node"):
        nodes.append(refs["node"])
    versions = {
        m.FlowVersion: {refs.get("workflow_version_id")},
        m.AgentVersion: set(),
        m.SkillVersion: {refs.get("skill_version_id")},
    }
    for node in nodes:
        versions[m.FlowVersion].update(node.get("flow_ids", []))
        versions[m.AgentVersion].add(node.get("agent_version_id"))
        versions[m.SkillVersion].update(node.get("skill_ids", []))
    state = []
    for cls, ids in versions.items():
        ids.discard(None)
        if not ids:
            continue
        qs = active(cls, owner_id=uid, id__in=ids).order_by("id")
        if cls == m.AgentVersion:
            from domains.agents import available_versions

            heads = m.AgentDefinition.objects.filter(owner_id=uid, id=OuterRef("definition_id"))
            qs = (
                available_versions(uid)
                .filter(id__in=ids)
                .order_by("id")
                .annotate(access=Subquery(heads.values("access_version")))
            )
            # 初始代次沿用旧摘要，追加版本不改变授权。撤权后即使重新启用也不重用旧摘要。
            bindings = [
                row[:3] if row[3] == 1 else row
                for row in qs.values_list("id", "project_id", "lock_version", "access")
            ]
        else:
            bindings = list(qs.values_list("id", "project_id", "lock_version"))
        require(
            len(bindings) == len(ids) and all(row[1] in (None, pid) for row in bindings),
            409,
            "binding_changed",
        )
        state.append(bindings)
    return state


def model_access(b, pk):
    """单模型操作用同一次读取生成预览内容和待复核的授权摘要。"""
    permission(b.owner_id, b.project_id)
    c, p = profile(b.owner_id, pk)
    access = _authorization(b.owner_id, b.project_id, {}, [(c, p)])
    return c, p, access


def authorization(uid, pid, refs, *, lock_models=False):
    keys = {refs["model_profile_id"], *refs.get("candidate_profile_ids", [])}
    if refs.get("fallback_profile_id"):
        keys.add(refs["fallback_profile_id"])
    keys.update(
        n["model_profile_id"]
        for group in refs.get("plan", [])
        for n in group
        if n.get("model_profile_id") and not n.get("disabled")
    )
    targets = (
        locked_profiles(uid, keys) if lock_models else (profile(uid, pk) for pk in sorted(keys))
    )
    return _authorization(uid, pid, refs, targets)


def _authorization(uid, pid, refs, targets):
    state = binding_versions(uid, pid, refs) if refs.get("binding_snapshot") else []
    for c, p in targets:
        state.append([c.id, c.endpoint_version, c.authorized_version, p.id, runtime_version(p)])
    if pid:
        state.append(one(m.DataPolicy, owner_id=uid, project_id=pid).lock_version)
    pref = active(m.AuthorPreference, owner_id=uid, feature="external_allowed").first()
    state.append(pref.lock_version if pref else None)
    asset_ids = set(refs.get("asset_ids", []))
    if refs.get("style_profile_id") and refs["style_profile_id"] not in refs.get(
        "excluded_ids", []
    ):
        style = one(
            m.StyleProfile,
            owner_id=uid,
            project_id=pid,
            id=refs["style_profile_id"],
            approval="approved",
        )
        asset_ids.update(style.sample_refs)
    for pk in sorted(asset_ids):
        if pk not in refs.get("excluded_ids", []):
            state.append(one(m.Asset, owner_id=uid, pk=pk).lock_version)
            state.append(
                one(
                    m.ResourceGrant, owner_id=uid, project_id=pid, asset_id=pk, revoked_at=None
                ).lock_version
            )
    if refs.get("style_profile_id") and refs["style_profile_id"] not in refs.get(
        "excluded_ids", []
    ):
        state.append(
            one(
                m.StyleProfile, owner_id=uid, project_id=pid, id=refs["style_profile_id"]
            ).lock_version
        )
    # 核准范围包含本轮固定提示词。旧 Worker 无法复核新快照，因此会在外发前拒绝。
    if "planning_prompt" in refs:
        state.append(["planning_prompt", refs["planning_prompt"]])
    return digest(state)


def validate(t):
    uid = t.owner_id
    one(m.Account, id=uid, account_kind="author")
    permission(uid, t.project_id)
    refs = t.input_refs
    if t.status not in ("completed", "cancelled") and (
        refs.get("plan") or refs.get("workflow_version_id") or refs.get("skill_version_id")
    ):
        # 旧工作流和调试快照未冻结完整授权，历史结果保留原有校验规则。
        require(
            refs.get("binding_snapshot")
            and all("ancestors" in node for group in refs.get("plan", []) for node in group)
            and (
                "auto_policy" in refs
                or not any(
                    node["type"] == "review"
                    or (node["type"] == "memory" and node.get("operation") == "propose")
                    for group in refs.get("plan", [])
                    for node in group
                )
            ),
            409,
            "workflow_preview_required",
        )
    require(
        t.input_refs.get("access_version") == authorization(uid, t.project_id, t.input_refs),
        409,
        "authorization_changed",
    )
    if t.kind == "book_discussion":
        require(t.scope == "personal" and t.author_confirmed_at, 409, "invalid_scope")
        return None
    if t.study_id:
        one(m.Study, owner_id=uid, id=t.study_id)
        v = active(m.StudyVersion, owner_id=uid, study_id=t.study_id).order_by("-version").first()
        require(v and str(v.id) == t.input_refs["version_id"], 409, "stale_edition")
        return None
    b = branch(uid, t.project_id, t.branch_id)
    if "auto_policy" in refs:
        from domains.automation import check_policy

        check_policy(t)
    elif t.kind == "extract":
        cfg = one(
            m.ProjectOverride,
            owner_id=uid,
            project_id=b.project_id,
            feature="extraction",
            mode="on",
        )
        require(cfg.lock_version == t.input_refs["switch_version"], 409, "extraction_changed")
    if refs.get("feedback_suggestion_id"):
        from domains.tasks import feedback_source

        require(
            feedback_source(b, refs) == (refs["feedback"], refs["feedback_depth"]),
            409,
            "stale_candidate",
        )
    # 追问只取作者点选的那一份提案，历史对话不递归附加到新一轮。
    if refs.get("discussion_source") and t.status != "completed":
        from domains.planning import discussion_input

        require(
            discussion_input(b, refs["question"], refs["discussion_source"]) == refs["sample"],
            409,
            "stale_outline",
        )
    if "composition_id" in refs:
        from domains.planning import check_composition

        check_composition(b, refs)
    # 执行时校验整批。完成后由 decide_plan 逐章校验，已采纳的同批章不阻塞其他章。
    if "outline_basis" in t.input_refs and t.status != "completed":
        from domains.planning import outline_basis

        require(
            outline_basis(b, t.input_refs["chapter_ids"]) == t.input_refs["outline_basis"],
            409,
            "stale_outline",
        )
    if "context_hash" in t.input_refs:
        from domains.resources import context

        require(
            digest(context(b, t.input_refs)) == t.input_refs["context_hash"], 409, "stale_context"
        )
    if t.kind == "extract":
        # 同一正文可多次定稿。旧任务没有精确定稿凭据时也不能继续执行。
        require(
            refs.get("finalization_id")
            and active(
                m.Finalization,
                **scope(b),
                id=refs["finalization_id"],
                chapter_id=t.chapter_id,
                revision_id=t.base_revision,
                revoked_at=None,
                replaced_at=None,
            ).exists(),
            409,
            "stale_revision",
        )
    if t.chapter_id:
        h = s.head(b, t.chapter_id)
        if "protection_basis" in refs:
            require(s.protection_basis(b, h) == refs["protection_basis"], 409, "protection_changed")
        require(
            t.input_refs.get("head_version", h.lock_version) == h.lock_version,
            409,
            "stale_revision",
        )
        require(
            t.base_revision == (h.final_id if t.kind == "extract" else h.draft_id),
            409,
            "stale_revision",
        )
    return b


def validate_result(task):
    # 作者已经采纳的正文保持独立。尚未采纳的候选和修复须重新核对来源。
    try:
        validate(task)
    except Problem as exc:
        raise Problem(409, "stale_result", "来源、授权或正文已变更，请重新核对") from exc


def locked_task(pk):
    return active(m.Task, id=pk).select_for_update().get()


def find_locked_task(pk):
    # 策划对话可能在派发、模型返回或回收租约前被作者删除。
    try:
        return locked_task(pk)
    except m.Task.DoesNotExist:
        return None


def mark(t, status, reason=None):
    if t.status == "queued" and status in ("paused", "cancelled"):
        # 已被领取者锁定的派发项由它复核代次，避免与领取时的锁顺序冲突。
        for job in active(m.Outbox, task_id=t.id, processed_at=None).select_for_update(
            skip_locked=True
        ):
            change(job, processed_at=now())
    if t.kind == "study" and status in ("paused", "failed", "uncertain", "cancelled"):
        from domains.studies import snapshot

        # 汇总失败不能让暂停、取消或异常收敛也失败。保留分片供重试。
        try:
            with actor(SYSTEM):
                snapshot(t)
        except Exception as exc:  # noqa: BLE001 - 隔离汇总失败，保留原任务状态
            logging.getLogger(__name__).warning(
                "study_snapshot task=%s error=%s", t.id, type(exc).__name__
            )
            reason = reason or "study_snapshot_failed"
    change(t, status=status, queue_reason=reason)
    event(t, status, {"reason": reason} if reason else {})


def unresolved_calls(task_id, generation=None):
    runs = active(m.NodeRun, task_id=task_id)
    if generation is not None:
        runs = runs.filter(generation=generation)
    return active(
        m.ModelCall, node_run_id__in=runs.values("id"), status__in=["running", "uncertain"]
    ).exists()


def claim(*, can_start=True):
    with actor(SYSTEM):
        # 多进程共同使用同一把短事务锁，计数到占位之间不能被另一领取者插入。
        limit = active(m.SitePolicy).select_for_update().get().worker_limit
        for n in active(m.NodeRun, status="running", lease_until__lt=now()).order_by("lease_until")[
            :20
        ]:
            t = find_locked_task(n.task_id)
            if t is None:
                continue
            n.refresh_from_db()
            if n.status != "running" or n.lease_until >= now():
                continue
            change(n, status="uncertain")
            if t.status == "running" and t.generation == n.generation:
                mark(t, "uncertain", "lease_expired")
        running = dict(
            active(m.Task, status="running").values_list("owner_id").annotate(total=Count("id"))
        )
        full = {uid for uid, count in running.items() if count >= AUTHOR_WORKER_LIMIT}
        # 已经获得过执行机会的作者从最近一次 started 重新排队。同一作者仍按到期顺序领取。
        last_turn = active(m.TaskEvent, owner_id=OuterRef("owner_id"), kind="started").order_by(
            "-created_at"
        )
        priority = [Case(When(owner_id__in=full, then=1), default=0)] if full else []
        job = (
            active(m.Outbox, processed_at=None, deliver_after__lte=now())
            .select_for_update(skip_locked=True)
            .order_by(
                *priority,
                Greatest("deliver_after", Subquery(last_turn.values("created_at")[:1])),
                "deliver_after",
                "id",
            )
            .first()
        )
        if not job:
            return None
        t = find_locked_task(job.task_id)
        if not t or t.status != "queued" or job.event_key.split(":")[1] != str(t.generation):
            change(job, processed_at=now(), attempt=job.attempt + 1)
            return None
        if sum(running.values()) >= limit:
            reason = "worker_limit"
        elif t.owner_id in full:
            reason = "author_worker_limit"
        elif not can_start:
            reason = "waiting_for_worker"
        else:
            reason = None
        if reason:
            if t.queue_reason != reason:
                change(t, queue_reason=reason)
            return None
        change(job, processed_at=now(), attempt=job.attempt + 1)
        try:
            validate(t)
            profile(t.owner_id, t.input_refs["model_profile_id"])
        except Problem as exc:
            mark(t, "stale", exc.code)
            return None
        change(t, status="running", queue_reason=None)
        event(t, "started")
        return add(
            m.NodeRun,
            task_id=t.id,
            owner_id=t.owner_id,
            generation=t.generation,
            node_path=t.kind,
            round_no=0,
            attempt=1,
            status="running",
            lease_owner=uuid4().hex,
            lease_until=now() + timedelta(minutes=3),
        )


def owns_lease(t, n):
    # 在持有主任务行锁的事务中检查，异常收尾与正常写回共用执行权规则。
    return (
        t.generation == n.generation
        and t.status == "running"
        and active(
            m.NodeRun,
            pk=n.id,
            task_id=t.id,
            generation=n.generation,
            lease_owner=n.lease_owner,
            lease_until__gt=now(),
            status="running",
        ).exists()
    )


def leased_task(n):
    t = find_locked_task(n.task_id)
    require(t and owns_lease(t, n), 409, "stale_lease")
    return t


def current(n):
    t = leased_task(n)
    return t, validate(t)


def renew(n, task):
    """调用者须在同一事务中通过 current 复核并锁定任务。"""
    change(n, lease_until=now() + timedelta(minutes=3))
    if n.node_path.startswith("flow/"):
        active(
            m.NodeRun,
            task_id=n.task_id,
            generation=n.generation,
            node_path=task.kind,
            status="running",
        ).update(lease_until=n.lease_until)


def invoke(n, prompt, profile_id=None, guard=None):
    try:
        return invoke_once(n, prompt, profile_id, guard)
    except Problem as exc:
        if exc.code != "model_error":
            raise
        with actor(SYSTEM):
            task, _ = current(n)
            fallback = task.input_refs.get("fallback_profile_id")
            if not fallback or str(fallback) == str(
                profile_id or task.input_refs["model_profile_id"]
            ):
                raise
        return invoke_once(n, prompt, fallback, guard)


def invoke_once(n, prompt, profile_id=None, guard=None):
    with actor(SYSTEM):
        t = leased_task(n)
        # 先取本次待发送的配置，再复核任务保存的授权版本，防止核验后读到新参数。
        conn, p = profile(t.owner_id, profile_id or t.input_refs["model_profile_id"])
        if guard:
            guard()
        validate(t)
        provider.check_window(conn.protocol, p, prompt, t.input_refs.get("context_chars"))
        provider.address(conn.endpoint, conn.protocol)
        call = add(
            m.ModelCall,
            owner_id=t.owner_id,
            node_run_id=n.id,
            call_id=uuid4(),
            model_profile_id=p.id,
            model_name=p.model_name,
            basis="unknown",
            status="running",
        )

    def delta(text):
        with actor(SYSTEM):
            task, _ = current(n)
            renew(n, task)
            if text is not None:
                event(task, "delta", {"text": text, "node_run_id": n.id})

    stream = None
    if t.input_refs.get("stream_version") and t.kind == "book_discussion":
        from .discussion_stream import DiscussionStream

        stream = DiscussionStream(n)
    usage = {}
    try:
        if conn.protocol == "opencode_go":
            output, usage = provider.complete(
                conn, p, prompt, stream or delta, session_id=str(t.id)
            )
        else:
            output, usage = provider.complete(conn, p, prompt, stream or delta)
        if stream and isinstance(output, str):
            stream.flush()
        require(
            (isinstance(prompt, provider.ChatRequest) and isinstance(output, provider.ToolBatch))
            or (isinstance(output, str) and output.strip()),
            502,
            "empty_response",
        )
    except Exception as exc:
        # 流未结束时失去租约，无法推断服务端已停止生成。已返回的用量仍归本次调用。
        failed = isinstance(exc, Problem) and exc.code != "stale_lease"
        status = "failed" if failed else "uncertain"
        finish_call(n, call, p, status, getattr(exc, "model_usage", usage))
        raise
    finish_call(n, call, p, "completed", usage)
    return output


def finish_call(n, call, p, status, usage):
    with actor(SYSTEM):
        change(call, status=status, **metering(p, usage))
        if status != "completed" and not usage:
            return
        task = find_locked_task(n.task_id)
        if task and task.status == "running" and task.generation == n.generation:
            event(
                task,
                "usage",
                {
                    "call_id": call.call_id,
                    "input_tokens": call.input_tokens,
                    "output_tokens": call.output_tokens,
                    "basis": call.basis,
                    "amount": call.amount,
                    "currency": call.currency,
                },
            )


def execute(n):
    with actor(SYSTEM):
        t, b = current(n)
    if t.kind in ("analyze_history", "question", "extract"):
        from domains.memory import execute_analysis, execute_question

        return (execute_analysis if t.kind != "question" else execute_question)(n, t, b)
    if t.kind in ("debug", "planning", "resource_organize"):
        from domains.flows import execute_sample

        return execute_sample(n, t, b)
    if t.kind == "inline":
        from domains.automation import complete_inline

        return complete_inline(n, t, b)
    if t.kind == "review":
        from domains.review import execute as review

        return review(n, t, b)
    if t.kind == "book_discussion":
        from domains.discussions import execute as discuss

        return discuss(n, t)
    if t.kind == "study":
        from domains.studies import execute_study

        return execute_study(n, t)
    with actor(SYSTEM):
        refs = t.input_refs
        rev = one(m.Revision, **scope(b), id=t.base_revision)
        from domains.resources import context
        from domains.retrieval import draft_input, writing_scope

        draft = draft_input(b, rev, refs)
        prompt = encode(
            {
                "context": context(b, refs),
                "instruction": refs["instruction"],
                "draft": draft,
                "task": t.kind,
                **writing_scope(refs),
            }
        )
    if refs.get("plan"):
        from .flow import run

        return run(n, t, b, draft)
    results = t.input_refs.get("completed_candidates", []).copy()
    profiles = refs.get("candidate_profile_ids") or [None] * refs["candidate_count"]
    for pk in profiles[len(results) :]:
        results.append(invoke(n, prompt, pk))
        with actor(SYSTEM):
            task, _ = current(n)
            change(task, input_refs=task.input_refs | {"completed_candidates": results})
    output = results[0]
    with actor(SYSTEM):
        t, b = current(n)
        if t.kind == "write":
            for candidate in results:
                add(
                    m.Suggestion,
                    **scope(b),
                    task_id=t.id,
                    node_run_id=n.id,
                    chapter_id=t.chapter_id,
                    base_revision=t.base_revision,
                    range_ref=refs.get("locked_paragraphs", []),
                    candidate_ref=candidate,
                    status="pending",
                )
        else:
            raise Problem(422, "unknown_task")
        change(n, status="completed", output_ref=output)
        mark(t, "completed")


def tick():
    n = claim()
    if not n:
        return False
    return run_claimed(n)


def run_claimed(n):
    try:
        execute(n)
    except Exception as exc:  # noqa: BLE001 - Worker 必须收敛适配器异常并持久化状态
        reason = exc.code if isinstance(exc, Problem) else type(exc).__name__
        if not isinstance(exc, Problem):
            logging.getLogger(__name__).warning("node=%s error=%s", n.id, reason)
        with actor(SYSTEM):
            t = find_locked_task(n.task_id)
            if not t or not owns_lease(t, n):
                return True
            uncertain = unresolved_calls(n.task_id, n.generation)
            state = (
                "uncertain"
                if uncertain
                else (
                    "stale"
                    if isinstance(exc, Problem) and exc.status in {403, 404, 409}
                    else "failed"
                )
            )
            if active(
                m.NodeRun,
                id=n.id,
                status="running",
                generation=n.generation,
                lease_owner=n.lease_owner,
                lease_until__gt=now(),
            ).update(status=state):
                mark(t, state, reason)
    return True
