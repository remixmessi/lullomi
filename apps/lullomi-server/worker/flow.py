"""按拓扑层运行。并行节点只读同一份上游输出，分别保存进度。"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

from django.db import connections
from django.utils.timezone import now

from common.agent import SOURCES
from common.db import SYSTEM, active, actor, add, change, digest, encode, one, require, scope
from common.templates import render_prompt
from domains import models as m
from domains.flows import enabled, matches
from domains.resources import context
from domains.retrieval import writing_scope

from . import agent, engine


def evaluate(root_id, node, prior, draft, threaded=False):
    key = node["id"]
    kind = node["type"]
    prior = {pk: prior[pk] for pk in node["ancestors"]}
    try:
        with actor(SYSTEM):
            parent = one(m.NodeRun, id=root_id)
            t, b = engine.current(parent)
            refs = t.input_refs
            n = add(
                m.NodeRun,
                owner_id=t.owner_id,
                task_id=t.id,
                generation=t.generation,
                node_path="flow/" + key,
                round_no=0,
                attempt=1,
                status="running",
                lease_owner=uuid4().hex,
                lease_until=now() + timedelta(minutes=3),
            )
            engine.event(t, "node_started", {"node_id": key, "node_run_id": n.id})
            allowed = node.get("context_sources", SOURCES)
            ctx = {k: v for k, v in context(b, refs).items() if k in allowed}
        try:
            proposals = None
            if node.get("disabled") or not enabled(node, prior):
                out = None
            elif kind == "condition":
                out = matches(node, prior)
            elif kind == "author_confirm" and node["inputs"]:
                values = {name: prior[src] for name, src in node["inputs"].items()}
                require(all(x is not None for x in values.values()), 422, "missing_input")
                out = refs.get("approved", {}).get(
                    key, values["text"] if set(values) == {"text"} else values
                )
            elif kind in ("author_confirm", "author_review"):
                out = True
            elif kind == "knowledge":
                out = {"notes": ctx.get("notes", [])}
            elif kind == "memory" and node.get("operation") == "propose":
                prompt = encode(
                    {
                        "task": "从本次已定稿的原文提取记忆候选，返回 JSON 数组，每项含 body 与逐字引用 quote。",
                        "text": draft,
                    }
                )
                rows = json.loads(engine.invoke(n, prompt, node.get("model_profile_id")))
                require(isinstance(rows, list) and len(rows) <= 100, 422, "invalid_memory")
                rev = one(m.Revision, **scope(b), pk=t.base_revision)
                proposals = []
                for row in rows:
                    require(
                        isinstance(row, dict)
                        and isinstance(row.get("body"), str)
                        and row["body"].strip(),
                        422,
                        "invalid_memory",
                    )
                    quote = row.get("quote")
                    require(
                        isinstance(quote, str) and quote.strip() and draft.count(quote) == 1,
                        422,
                        "missing_evidence",
                    )
                    anchors = [p["id"] for p in rev.content_json if quote in p["text"]]
                    require(len(anchors) == 1, 422, "missing_evidence")
                    proposals.append(
                        {"quote": quote, "body": row["body"], "paragraph_id": anchors[0]}
                    )
                # 下游只看到待审数量，正文不会收到未经审核的推断。
                out = {"pending": len(proposals)}
            elif kind == "memory":
                out = {"facts": ctx["facts"]}
            elif kind == "context":
                out = ctx
            else:
                inputs = node.get("inputs", {})
                require(
                    all(prior.get(src) is not None for src in inputs.values()), 422, "missing_input"
                )
                candidate_keys = {
                    x["id"]
                    for group in refs["plan"]
                    for x in group
                    if x["type"] in ("write_candidate", "revise")
                }
                # 默认输入只保留确认后的章纲。明确映射的节点仍可用于版本对照。
                if not inputs:
                    replaced = {
                        x["inputs"]["text"]
                        for group in refs["plan"]
                        for x in group
                        if x["id"] in prior and x["id"] in refs.get("approved", {})
                    }
                    inputs = {k: k for k in prior if k not in replaced}
                rounds = min(node["rounds"], refs["max_revision_rounds"]) if kind == "revise" else 1
                count = refs["candidate_count"] if kind in ("write_candidate", "revise") else 1
                results = []
                for idx in range(count):
                    variables = {}
                    for name, src in inputs.items():
                        value = prior[src]
                        if (
                            kind == "revise"
                            and (src in candidate_keys or name == "candidate")
                            and isinstance(value, list)
                        ):
                            require(len(value) == count, 422, "missing_input")
                            value = value[idx]
                        variables[name] = agent.prompt_view(value, node["tools"])
                    if node.get("revision_checks"):
                        from domains.presets import revision_input

                        variables = revision_input(node, variables, idx, count)
                        if not variables["issues"]:
                            results.append(variables["candidate"])
                            continue
                    out = None
                    for step in range(rounds):
                        checkpoint = f"{key}/{idx}/{step}"
                        if checkpoint in refs.get("checkpoints", {}):
                            out = refs["checkpoints"][checkpoint]
                            continue
                        prompt = {
                            "task": kind,
                            "node": key,
                            "instruction": refs["instruction"],
                            "draft": draft,
                            "context": ctx,
                            "prior": variables,
                            "agent": render_prompt(
                                node.get("prompt"),
                                variables | {"draft": draft, "instruction": refs["instruction"]},
                            ),
                            "skills": node.get("skills", []),
                            "previous": out,
                            "candidate_index": idx,
                            "round": step + 1,
                        }
                        if kind in ("write_candidate", "revise"):
                            prompt.update(writing_scope(refs))
                        models = (
                            refs.get("candidate_profile_ids") if kind == "write_candidate" else None
                        )
                        out = agent.invoke(
                            n,
                            prompt,
                            models[idx] if models else node.get("model_profile_id"),
                            node,
                            refs,
                            checkpoint,
                        )
                        with actor(SYSTEM):
                            task, _ = engine.current(n)
                            state = task.input_refs
                            state.setdefault("checkpoints", {})[checkpoint] = out
                            change(task, input_refs=state)
                            change(n, round_no=step + 1)
                    if out:
                        results.append(out)
                out = results if len(results) > 1 else (results[0] if results else None)
            with actor(SYSTEM):
                task, _ = engine.current(n)
                state = task.input_refs
                if proposals is not None:
                    state.setdefault("proposals", {})[key] = proposals
                state.setdefault("outputs", {})[key] = out
                state.setdefault("runs", {})[key] = str(n.id)
                change(task, input_refs=state)
                change(
                    n, status="completed" if out is not None else "skipped", output_ref=encode(out)
                )
                engine.event(
                    task,
                    "node_completed",
                    {"node_id": key, "node_run_id": n.id, "status": n.status},
                )
            return key, out
        except Exception:
            with actor(SYSTEM):
                task = engine.locked_task(t.id)
                pending = active(
                    m.ModelCall, node_run_id=n.id, status__in=["running", "uncertain"]
                ).exists()
                active(m.NodeRun, id=n.id, status="running").update(
                    status="uncertain" if pending else "failed"
                )
                if task.status == "running" and task.generation == n.generation:
                    engine.event(task, "node_failed", {"node_id": key, "node_run_id": n.id})
            raise
    finally:
        if threaded:
            connections.close_all()


def ready_node(node, saved):
    # 跳过可选审稿、回退用尽修订轮数后，根据本次实际输入计算，不变更已授权的流程。
    if node.get("disabled"):
        return node
    kind = node["type"]
    if (kind == "author_confirm" and node.get("optional")) or node.get("revision_checks"):
        inputs = {name: src for name, src in node["inputs"].items() if saved.get(src) is not None}
        if node.get("revision_checks"):
            if not node["rounds"] or set(inputs) == {"candidate"}:
                return node | {"disabled": True}
            require("candidate" in inputs, 422, "missing_input")
        elif node["inputs"] and not inputs:
            return node | {"disabled": True}
        return node | {"inputs": inputs}
    return node


def run(n, t, b, draft):
    refs = t.input_refs
    plan = refs["plan"]
    saved = refs.get("outputs", {}).copy()
    ack = refs.get("confirmed", [])
    for group in plan:
        todo = [ready_node(x, saved) for x in group if x["id"] not in saved]
        for node in todo:
            if (
                node["type"] in ("author_confirm", "author_review")
                and not node.get("disabled")
                and node["id"] not in ack
                and enabled(node, saved)
            ):
                with actor(SYSTEM):
                    task, _ = engine.current(n)
                    active(m.NodeRun, id=n.id).update(status="awaiting_confirmation")
                    change(task, input_refs=task.input_refs | {"waiting": node["id"]})
                    engine.mark(task, "awaiting_confirmation")
                return
        limit = min(sum(not x.get("disabled") for x in todo), one(m.SitePolicy).worker_limit, 8)
        if limit > 1:
            with ThreadPoolExecutor(max_workers=limit) as pool:
                futures = [
                    pool.submit(evaluate, n.id, node, saved.copy(), draft, True) for node in todo
                ]
                saved.update(f.result() for f in futures)
        else:
            saved.update([evaluate(n.id, node, saved.copy(), draft) for node in todo])
    with actor(SYSTEM):
        task, b = engine.current(n)
        candidate = None
        runs = task.input_refs.get("runs", {})
        for node in [x for group in plan for x in group]:
            key = node["id"]
            output = saved[key]
            if node["type"] in ("write_candidate", "revise") and output:
                candidate = output
                writer = runs[key]
            if (
                node["type"] == "author_confirm"
                and key in task.input_refs.get("approved", {})
                and any(
                    x["id"] == node["inputs"].get("text")
                    and x["type"] in ("write_candidate", "revise")
                    for g in plan
                    for x in g
                )
            ):
                candidate = output
                writer = runs[key]
            if node["type"] == "memory" and output and node.get("operation") == "propose":
                for row in task.input_refs["proposals"][key]:
                    fact = add(
                        m.Fact,
                        **scope(b),
                        kind="general",
                        body=row["body"],
                        status="pending",
                        importance="major",
                        origin="workflow",
                        policy_version=1,
                    )
                    add(
                        m.FactSource,
                        **scope(b),
                        fact_id=fact.id,
                        chapter_id=t.chapter_id,
                        revision_id=t.base_revision,
                        paragraph_id=row["paragraph_id"],
                        quote=row["quote"],
                        checksum=digest(row["quote"]),
                    )
            if node["type"] == "review" and output:
                add(
                    m.ReviewIssue,
                    **scope(b),
                    task_id=t.id,
                    node_run_id=runs[key],
                    chapter_id=t.chapter_id,
                    revision_id=t.base_revision,
                    kind="review",
                    evidence_refs={"comment": output},
                    severity="suggestion",
                    disposition="pending",
                )
        require(candidate, 422, "no_candidate")
        for result in candidate if isinstance(candidate, list) else [candidate]:
            add(
                m.Suggestion,
                **scope(b),
                task_id=t.id,
                node_run_id=writer,
                chapter_id=t.chapter_id,
                base_revision=t.base_revision,
                range_ref=refs["locked_paragraphs"],
                candidate_ref=result,
                status="pending",
            )
        active(m.NodeRun, id=n.id).update(status="completed", output_ref=encode(candidate))
        engine.mark(task, "completed")
