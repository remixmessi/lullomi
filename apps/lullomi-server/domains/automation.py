"""作者与作品的逐项授权。每个开关独立留存最近一次有效值变化的版本。"""

from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, StrictBool

from common.db import (
    Problem,
    active,
    actor,
    add,
    branch,
    change,
    digest,
    one,
    replay,
    require,
    scope,
)
from common.web import C, Input, api
from worker import engine

from . import models as m
from . import services as s
from .connections import permission, profile

EXTRACTIONS = ("extraction", "character_extraction")
FEATURES = ("inline", "plot", "character", "foreshadow", "review", *EXTRACTIONS)
PRESETS = ("conservative", "balanced", "smart")
EVENTS = {
    "idle": ("inline",),
    "paragraph": ("plot", "character"),
    "chapter": ("plot", "foreshadow"),
    "before_final": ("review",),
}
CHECKS = {"plot": "剧情逻辑", "character": "人物一致性", "foreshadow": "伏笔"}


def normalize(value):
    # 升级前偏好允许任意 JSON。未知格式不能用于打开新的开关。
    if not isinstance(value, dict) or value.get("preset") not in PRESETS:
        return {"preset": "conservative", "switches": {}}
    switches = value.get("switches", {})
    return {
        "preset": value["preset"],
        "switches": {k: v for k, v in switches.items() if k in FEATURES and type(v) is bool}
        if isinstance(switches, dict)
        else {},
    }


def effective(pref):
    preset = pref["preset"]
    values = dict.fromkeys(FEATURES, preset == "smart")
    if preset == "balanced":
        values.update(review="workflow", extraction=True, character_extraction=True)
    return values | pref["switches"]


def update_preferences(uid, data):
    if "default_model" in data:
        key = data["default_model"]
        if key is None:
            active(m.AuthorPreference, owner_id=uid, feature="default_model").update(
                is_deleted=True
            )
            data.pop("default_model")
        else:
            require(isinstance(key, str))
            try:
                data["default_model"] = str(UUID(key))
            except ValueError:
                raise Problem() from None
            profile(uid, data["default_model"])
    if "auto_trigger" not in data:
        return
    value = data["auto_trigger"]
    require(isinstance(value, dict) and set(value) <= {"preset", "switches"})
    switches = value.get("switches", {})
    require(
        isinstance(switches, dict)
        and set(switches) <= set(FEATURES)
        and all(type(v) is bool for v in switches.values())
    )
    old = active(m.AuthorPreference, owner_id=uid, feature="auto_trigger").first()
    raw = old.value_json if old else {"preset": "balanced"}
    before = normalize(raw)
    preset = value.get("preset", before["preset"])
    require(preset in PRESETS)
    after = {
        "preset": preset,
        "switches": ({} if "preset" in value else before["switches"]) | switches,
    }
    versions = raw.get("_versions", {}) if isinstance(raw, dict) else {}
    versions = versions.copy() if isinstance(versions, dict) else {}
    prior = effective(before)
    for key, enabled in effective(after).items():
        if enabled != prior[key]:
            versions[key] = uuid4().hex
    data["auto_trigger"] = after | {"_versions": versions}


def update_project(uid, pid, data):
    require(
        isinstance(data, dict)
        and set(data) <= set(FEATURES)
        and all(mode in ("on", "off", "inherit") for mode in data.values())
    )
    rows = {row.feature: row for row in active(m.ProjectOverride, owner_id=uid, project_id=pid)}
    legacy = rows.get("extraction")
    paired = (
        legacy
        and isinstance(legacy.value_json, dict)
        and "model_profile_id" in legacy.value_json
        and "character_extraction" not in rows
    )
    # 旧版单行配置同时控制两项。分开修改前保留作者原先对另一项的选择。
    if (
        paired
        and "extraction" in data
        and legacy.mode != data["extraction"]
        and "character_extraction" not in data
    ):
        add(
            m.ProjectOverride,
            owner_id=uid,
            project_id=pid,
            feature="character_extraction",
            mode=legacy.mode,
            value_json=legacy.value_json,
        )
    for key, mode in data.items():
        row = rows.get(key)
        if row:
            if row.mode != mode:
                change(row, mode=mode, value_json={})
        elif mode != "inherit" or (key == "character_extraction" and paired):
            add(
                m.ProjectOverride,
                owner_id=uid,
                project_id=pid,
                feature=key,
                mode=mode,
                value_json={},
            )


class Policy:
    def __init__(self, uid, pid):
        prefs = {
            x.feature: x
            for x in active(
                m.AuthorPreference, owner_id=uid, feature__in=["auto_trigger", "default_model"]
            )
        }
        raw = (
            prefs["auto_trigger"].value_json if "auto_trigger" in prefs else {"preset": "balanced"}
        )
        versions = raw.get("_versions", {}) if isinstance(raw, dict) else {}
        versions = versions if isinstance(versions, dict) else {}
        self.pref = normalize(raw)
        self.values = effective(self.pref)
        self.modes = {}
        self.versions = {}
        self.default = prefs.get("default_model")
        self.book_model = None
        rows = {
            r.feature: r
            for r in active(m.ProjectOverride, owner_id=uid, project_id=pid, feature__in=FEATURES)
        }
        legacy = rows.get("extraction")
        if (
            legacy
            and isinstance(legacy.value_json, dict)
            and "model_profile_id" in legacy.value_json
        ):
            rows.setdefault("character_extraction", legacy)
        for key in FEATURES:
            row = rows.get(key)
            mode = row.mode if row else "inherit"
            self.modes[key] = mode
            if mode != "inherit":
                self.values[key] = mode == "on"
            if key in EXTRACTIONS and mode == "on" and isinstance(row.value_json, dict):
                self.book_model = row.value_json.get("model_profile_id") or self.book_model
            self.versions[key] = [
                row.id if row else None,
                row.lock_version if row else None,
                versions.get(key) if mode == "inherit" else None,
                self.values[key],
            ]

    def model(self, extraction=False):
        local = extraction and self.book_model
        value = local or (self.default.value_json if self.default else None)
        try:
            return str(UUID(value)) if isinstance(value, str) else None
        except ValueError:
            return None

    def describe(self):
        return {
            "preset": self.pref["preset"],
            "overrides": self.modes,
            "effective": self.values,
            "local_proofreading": True,
            "model_profile_id": self.model(),
            "extraction_model_id": self.model(True),
        }

    def freeze(self, keys, *, workflow=False):
        versions = {k: self.versions[k] for k in keys}
        if (
            not workflow
            and self.default
            and not (self.book_model and set(keys) <= set(EXTRACTIONS))
        ):
            versions["model"] = [self.default.id, self.default.lock_version]
        return {"features": list(keys), "workflow": workflow, "version": digest(versions)}


def check_policy(task):
    old = task.input_refs["auto_policy"]
    policy = Policy(task.owner_id, task.project_id)
    require(
        old == policy.freeze(old["features"], workflow=old["workflow"]),
        409,
        "automatic_policy_changed",
    )
    if not old["workflow"]:
        require(
            policy.model(task.kind == "extract") == task.input_refs["model_profile_id"],
            409,
            "automatic_policy_changed",
        )


def apply_to_flow(b, params, nodes):
    switches = {}
    for node in nodes.values():
        if node["type"] == "review":
            switches[node["id"]] = "review"
        if node["type"] == "memory" and node.get("operation") == "propose":
            switches[node["id"]] = "extraction"
    if not switches:
        return
    policy = Policy(b.owner_id, b.project_id)
    params["auto_policy"] = policy.freeze(sorted(set(switches.values())), workflow=True)
    for key, feature in switches.items():
        if not policy.values[feature]:
            nodes[key]["disabled"] = True


class AssistanceEvent(Input):
    event: Literal["idle", "paragraph", "chapter", "before_final"]
    base_revision_id: UUID
    composing: StrictBool
    cursor: int | None = Field(None, ge=0, strict=True)


@api.post(C + "/assistance")
def assistance(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: AssistanceEvent):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)

        def submit():
            from .review import prepare

            require(h.draft_id == data.base_revision_id, 409, "stale_revision")
            text = s.draft(h)["plain_text"]
            cursor = data.cursor
            require((cursor is not None) == (data.event in ("idle", "paragraph")))
            require(cursor is None or cursor <= len(text))

            def skipped(reason):
                return {"task_id": None, "reason": reason, "features": []}

            if data.composing:
                return skipped("composing")
            policy = Policy(uid, project_id)
            keys = [k for k in EVENTS[data.event] if policy.values[k] is True]
            if not keys:
                return skipped(
                    "workflow"
                    if data.event == "before_final" and policy.values["review"] == "workflow"
                    else "disabled"
                )
            model = policy.model()
            if not model:
                return skipped("no_model")
            try:
                permission(uid, project_id)
                profile(uid, model)
            except Problem as exc:
                return skipped("no_model" if exc.status == 404 else exc.code)
            params = {
                "model_profile_id": model,
                "event": data.event,
                "head_version": h.lock_version,
                "auto_policy": policy.freeze(keys),
            }
            if data.event == "idle":
                if not text[:cursor].strip():
                    return skipped("empty")
                position = [cursor, cursor]
                params.update(
                    selection=position, protection_basis=s.protection_basis(b, h, position)
                )
                kind = "inline"
            else:
                kind = "review"
                if data.event == "paragraph":
                    stop = text.find("\n", cursor)
                    start = text.rfind("\n", 0, cursor) + 1
                    params["selection"] = [start, stop if stop != -1 else len(text)]
                    text = text[slice(*params["selection"])]
                if not text.strip():
                    return skipped("empty")
                params.update(
                    checks=[CHECKS[k] for k in keys]
                    if data.event != "before_final"
                    else ["基础校对", "剧情逻辑", "人物一致性", "伏笔"],
                    instruction="审核当前范围，保留可核对的依据。",
                )
                prepare(b, params, [chapter_id])
            key = digest(
                [
                    "assistance",
                    b.id,
                    chapter_id,
                    h.draft_id,
                    params,
                    engine.authorization(uid, project_id, params),
                ]
            )
            t = active(m.Task, **scope(b), idempotency_key=key).first()
            if not t:
                t = engine.submit(uid, params, kind, key, b, chapter=chapter_id, rev=h.draft_id)
            return {"task_id": t.id, "reason": None, "features": keys}

        return replay(request, data.model_dump(), submit)


def complete_inline(n, t, b):
    from common.db import SYSTEM, encode

    cursor = t.input_refs["selection"][0]
    rev = one(m.Revision, **scope(b), id=t.base_revision)
    prompt = encode(
        {
            "task": "仅补全光标处的一句，输出单行正文，最多 120 字，不得续写整章。",
            "prefix": rev.plain_text[max(0, cursor - 1200) : cursor],
        }
    )
    output = engine.invoke(n, prompt)
    require(
        len(output) <= 120
        and len(output.splitlines()) == 1
        and "\n" not in output
        and "\r" not in output,
        422,
        "invalid_completion",
    )
    with actor(SYSTEM):
        task, _ = engine.current(n)
        add(
            m.Suggestion,
            **scope(b),
            task_id=t.id,
            node_run_id=n.id,
            chapter_id=t.chapter_id,
            base_revision=t.base_revision,
            range_ref=[],
            candidate_ref=output,
            status="pending",
        )
        change(n, status="completed", output_ref=output)
        engine.mark(task, "completed")
