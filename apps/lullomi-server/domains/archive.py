"""个人数据包。只接受下列内容和字段，所有外部标识在包内重新分配。"""

import json
from base64 import b64decode, b64encode
from hashlib import sha256
from uuid import UUID, uuid4

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.timezone import now
from pydantic import Field

from common.db import Problem, active, add, branch, change, digest, encode, one, require, scope
from common.web import Input

from . import book_settings
from . import models as m
from . import services as s
from .files import policy, read, store

BOOK = {
    m.Volume: "title sort_key",
    m.Chapter: "title sort_key volume_id chapter_kind display_number",
    m.Revision: "chapter_id seq parent_id content_json plain_text schema_version checksum origin word_count",
    m.ChapterHead: "chapter_id draft_id final_id",
    m.Finalization: "chapter_id revision_id confirmed_at revoked_at replaced_at operation_id",
    m.Annotation: "chapter_id revision_id paragraph_id range_start range_end kind body current_revision_id current_anchor status",
    m.ProtectedRange: "chapter_id revision_id paragraph_id range_start range_end reason",
    m.World: "name description rules",
    m.EntityType: "world_id definition_id version name schema_json",
    m.Entity: "world_id type_id name normalized attributes locked",
    m.Alias: "entity_id alias normalized",
    m.OutlineNode: "parent_id chapter_id title kind position body locked revision_no status",
    m.PlanningItem: "mode outline_id proposal status locked",
    m.Plotline: "title summary status",
    m.PlotlineLink: "plotline_id outline_id",
    m.Foreshadow: "title status planned_chapter_id note",
    m.ForeshadowEvent: "foreshadow_id chapter_id revision_id action note",
    m.Fact: "kind body status importance policy_version origin",
    m.FactSource: "fact_id chapter_id revision_id paragraph_id quote checksum",
    m.MemoryDecision: "fact_id before_state after_state reason",
    m.WritingDelta: "chapter_id revision_id operation_id manual_added ai_accepted removed origin recorded_at",
    m.Knowledge: "character_id fact_id learned_at belief",
    m.StoryEvent: "chapter_id revision_id title story_time status",
    m.EntityState: "entity_id state_json event_id source_id valid_from valid_to",
    m.Relation: "subject_id predicate object_id event_id source_id valid_from valid_to",
    m.ChapterHandoff: "chapter_id revision_id status summary pending_items source_refs author_notes approved_at",
    m.ImportJob: "file_id manifest_hash mode mapping order_version status",
    m.ReleaseSlot: "kind queue_version chapter_id position",
    m.ReleaseRecord: "chapter_id revision_id channel published_at marked_at queue_version position note",
}
STUDY = {
    m.StudyVersion: "version file_id manifest_hash source_status",
    m.StudyChapter: "version_id chapter_key ordinal title text_ref checksum",
    m.StudyRun: "version_id scope dimensions config_hash",
    m.StudySelection: "version_id run_id chapter_key",
    m.StudyItem: "version_id run_id chapter_key part_no status",
    m.StudyReport: "version_id run_id generation coverage summary",
    m.StudyFinding: "version_id run_id report_id dimension kind claim exercise",
    m.StudyEvidence: "version_id run_id finding_id chapter_key part_no paragraph_id range_start range_end quote checksum",
}


class Container(Input):
    title: str
    records: dict[str, list[dict]]
    synopsis: str | None = None
    genre: str | None = None
    source_id: str | None = None
    language: book_settings.Language = Field("zh-Hans", exclude_if=lambda value: value == "zh-Hans")
    status: book_settings.BookStatus = Field("active", exclude_if=lambda value: value == "active")
    cover_base64: str | None = Field(None, exclude_if=lambda value: value is None)


class Note(Input):
    title: str
    body: str
    tags: list[str]
    kind: str
    file_id: str | None = None
    source_label: str | None = None


class Package(Input):
    version: int
    books: list[Container]
    notes: list[Note]
    studies: list[Container]
    libraries: dict[str, list[dict]] = Field(default_factory=dict)
    pending_styles: list[str] = Field(default_factory=list)
    files: dict[str, dict]
    checksum: str


LIBRARY = {
    m.SkillVersion: "definition_id version title schema_version definition project_id",
    m.AgentVersion: "definition_id version title schema_version definition project_id",
    m.FlowVersion: "definition_id version title schema_version definition project_id",
    m.StudyDimension: "definition_id version name question output_schema example",
    m.StudyTemplate: "definition_id title version",
    m.StudyTemplateItem: "template_version_id dimension_version_id position",
    m.StyleProfile: "project_id definition_id scene version method_text",
    m.WritingGoal: "project_id period metric target",
    m.AuthorPreference: "feature feature_enabled value_json",
}


PREFERENCES = {"theme", "layout", "writing_mode", "timezone"}
V2_BOOK = {
    k: v
    for k, v in BOOK.items()
    if k
    not in (
        m.PlanningItem,
        m.MemoryDecision,
        m.WritingDelta,
        m.StoryEvent,
        m.EntityState,
        m.Relation,
    )
}


def sanitize_definition(model, definition):
    if model == m.AgentVersion:
        definition.pop("model_profile_id", None)
    if model == m.FlowVersion:
        definition["requires_binding"] = True
        for node in definition["nodes"]:
            if node.pop("model_profile_id", None):
                node.setdefault("bindings", []).append("model_profile_id")
    return definition


def close_book_references(tables):
    """移除回收章留下的悬空关联，保留仍有效的故事内容和手工设定。"""

    def ids(model):
        return {x["id"] for x in tables[model._meta.db_table]}

    chapters = ids(m.Chapter)
    outlines = ids(m.OutlineNode)
    events = ids(m.StoryEvent)
    sources = ids(m.FactSource)
    for model in (m.EntityState, m.Relation):
        name = model._meta.db_table
        tables[name] = [
            x for x in tables[name] if x["event_id"] in events and x["source_id"] in sources
        ]
    tables["knowledge"] = [x for x in tables["knowledge"] if x["learned_at"] in chapters]
    tables["plotline_link"] = [x for x in tables["plotline_link"] if x["outline_id"] in outlines]
    tables["planning_item"] = [
        x for x in tables["planning_item"] if not x["outline_id"] or x["outline_id"] in outlines
    ]
    for row in tables["outline_node"]:
        if row["parent_id"] not in outlines:
            row["parent_id"] = None
    for row in tables["foreshadow"]:
        if row["planned_chapter_id"] and row["planned_chapter_id"] not in chapters:
            row.update(planned_chapter_id=None, status="needs_review")
    # 未采纳的旧任务只能作为历史提案查看，不能沿用原部署的外发授权。
    for row in tables["planning_item"]:
        if row["mode"] in ("rolling", "composition", "dialogue") or row["proposal"].get("source"):
            if row["status"] != "accepted":
                row.update(status="archived", locked=True)
            for field in ("task_id", "basis", "parent_id"):
                row["proposal"].pop(field, None)


def pack(uid, project_id=None, include=False, include_books=True, include_library=True):
    books = []
    studies = []
    notes = []
    pending_styles = []
    files = {}

    def attach(pk):
        if not pk or str(pk) in files:
            return
        obj = one(m.FileObject, owner_id=uid, id=pk)
        raw = read(obj)
        files[str(pk)] = {"checksum": obj.checksum, "data": b64encode(raw).decode()}
        if obj.media_type.startswith("text/plain; charset="):
            files[str(pk)]["encoding"] = obj.media_type.split("=")[-1]

    def collect(schema, where):
        tables = {}
        for model, cols in schema.items():
            qs = active(model, **where).order_by("created_at", "id")
            if model == m.AgentVersion:
                from .agents import available_versions

                qs = available_versions(uid).order_by("created_at", "id")
            if model == m.ImportJob:
                qs = qs.filter(status="completed")
            if schema is LIBRARY:
                if hasattr(model, "project_id"):
                    qs = qs.filter(Q(project_id=None) | Q(project_id__in=projects.values("id")))
                if model == m.AuthorPreference:
                    qs = qs.filter(feature__in=PREFERENCES)
            elif schema is BOOK:
                if hasattr(model, "chapter_id"):
                    qs = qs.exclude(
                        chapter_id__in=m.Chapter.objects.filter(**where)
                        .filter(Q(is_deleted=True) | Q(is_enabled=False))
                        .values("id")
                    )
                if model == m.Revision:
                    qs = qs.order_by("seq", "id")
            else:
                runs = active(m.StudyReport, **where).values("run_id")
                if model == m.StudyRun:
                    qs = qs.filter(id__in=runs)
                if hasattr(model, "run_id"):
                    qs = qs.filter(run_id__in=runs)
            rows = list(qs.values("id", *cols.split()))
            for row in rows:
                if schema is LIBRARY and "definition" in row:
                    sanitize_definition(model, row["definition"])
                if model == m.StudyVersion and not include:
                    row.update(file_id=None, source_status="missing")
                if model == m.StudyChapter and not include:
                    row["text_ref"] = None
                if model == m.StudyEvidence:
                    row["quote"] = row["quote"][:120]
                    row["range_end"] = row["range_start"] + len(row["quote"])
                    row["checksum"] = digest(row["quote"])
                attach(row.get("file_id"))
            tables[model._meta.db_table] = rows
        if schema is LIBRARY:
            # 停用、归档和回收的角色不随包恢复，节点改为待绑定。
            available = {str(r["id"]) for r in tables["agent_version"]}
            for flow in tables["flow_version"]:
                for node in flow["definition"]["nodes"]:
                    if node.get("agent_version_id") and node["agent_version_id"] not in available:
                        node.pop("agent_version_id")
                        node.setdefault("bindings", []).append("agent_version_id")
        if schema is BOOK:
            close_book_references(tables)
        return tables

    projects = active(m.Project, owner_id=uid)
    if project_id:
        projects = projects.filter(pk=project_id)
    elif not include_books:
        projects = projects.none()
    for p in projects:
        b = branch(uid, p.id, p.main_branch_id, True)
        books.append(
            Container(
                source_id=str(p.id),
                title=p.title,
                synopsis=p.synopsis,
                genre=p.genre,
                language=book_settings.describe(p)["language"],
                status=p.status,
                cover_base64=b64encode(
                    read(one(m.FileObject, owner_id=uid, id=p.cover_id))
                ).decode()
                if p.cover_id
                else None,
                records=collect(BOOK, scope(b)),
            )
        )
    libraries = {}
    if not project_id and include_library:
        libraries = collect(LIBRARY, {"owner_id": uid})
        pending_styles = list(
            active(m.StyleProposal, owner_id=uid, status="pending").values_list(
                "method_text", flat=True
            )
        )
        if not include_books:
            pending_styles.extend(
                active(
                    m.StyleProfile,
                    owner_id=uid,
                    project_id__in=active(m.Project, owner_id=uid).values("id"),
                    approval__in=["approved", "pending"],
                ).values_list("method_text", flat=True)
            )
        # 只保留作者自己的判断。恢复为私人笔记，原任务、外发许可和操作权限均不随包迁移。
        for project in active(m.Project, owner_id=uid):
            where = {"owner_id": uid, "project_id": project.id, "branch_id": project.main_branch_id}
            chapters = active(m.Chapter, **where).values("id")
            decisions = list(
                active(m.ReviewIssue, **where, chapter_id__in=chapters)
                .exclude(disposition="pending")
                .order_by("updated_at", "id")
                .values("kind", "severity", "disposition", "reason", "updated_at")
            )
            memories = list(
                active(m.MemoryDecision, **where, actor_id=uid)
                .order_by("created_at", "id")
                .values("before_state", "after_state", "reason", "created_at")
            )
            styles = list(
                active(m.StyleProfile, owner_id=uid, project_id=project.id)
                .exclude(approval="pending")
                .values("scene", "version", "approval", "approved_at")
            )
            if decisions or memories or styles:
                notes.append(
                    Note(
                        title="审核记录 · " + project.title,
                        kind="review_history",
                        tags=["审核记录"],
                        body=encode({"reviews": decisions, "memory": memories, "styles": styles}),
                    )
                )
        for note in active(m.Asset, owner_id=uid, body__isnull=False):
            attach(note.file_id)
            notes.append(
                Note(
                    title=note.title,
                    body=note.body,
                    tags=note.tags,
                    kind=note.kind,
                    source_label="迁移的拆书笔记"
                    if note.kind == "study_note" and (note.source_label or "").startswith("study:")
                    else note.source_label,
                    file_id=str(note.file_id) if note.file_id else None,
                )
            )
        for st in active(m.Study, owner_id=uid):
            studies.append(
                Container(
                    title=st.title, records=collect(STUDY, {"owner_id": uid, "study_id": st.id})
                )
            )
    pkg = Package(
        version=3,
        pending_styles=pending_styles,
        libraries=libraries,
        books=books,
        studies=studies,
        notes=notes,
        files=files,
        checksum="",
    )
    payload = pkg.model_dump(mode="json", exclude={"checksum"})
    raw = encode(payload | {"checksum": digest(payload)}).encode()
    require(len(raw) <= policy().upload_bytes, 413, "package_too_large")
    return raw


def verify(raw):
    try:
        pkg = Package.model_validate_json(raw, strict=True)
        require(
            pkg.version in (2, 3)
            and pkg.checksum
            == digest({k: v for k, v in json.loads(raw).items() if k != "checksum"}),
            422,
            "invalid_checksum",
        )
        for book in pkg.books:
            if book.cover_base64 is not None:
                book_settings.cover_bytes(book.cover_base64)
        for key, obj in pkg.files.items():
            UUID(key)
            require(
                set(obj) in ({"checksum", "data"}, {"checksum", "data", "encoding"})
                and obj.get("encoding", "utf-8") in ("utf-8", "gb18030", "big5", "utf-16")
                and sha256(b64decode(obj["data"], validate=True)).hexdigest() == obj["checksum"]
            )
        require(pkg.version == 3 or not (pkg.libraries or pkg.pending_styles))
        require(all(value.strip() for value in pkg.pending_styles))
        groups = [(BOOK if pkg.version == 3 else V2_BOOK, pkg.books), (STUDY, pkg.studies)]
        if pkg.libraries:
            groups.append((LIBRARY, [Container(title="library", records=pkg.libraries)]))
        for schema, containers in groups:
            for group in containers:
                require(set(group.records) == {model._meta.db_table for model in schema})
                seen = set()
                for model, cols in schema.items():
                    for row in group.records[model._meta.db_table]:
                        require(set(row) == {"id", *cols.split()} and row["id"] not in seen)
                        UUID(row["id"])
                        seen.add(row["id"])
                        if model == m.PlanningItem:
                            require(isinstance(row["proposal"], dict))
                            if row["status"] != "accepted" and (
                                row["mode"] in ("composition", "rolling", "dialogue")
                                or row["proposal"].get("source")
                            ):
                                row.update(status="archived", locked=True)
                            row["proposal"].pop("task_id", None)
                        if row.get("file_id"):
                            require(row["file_id"] in pkg.files)
                        if schema is LIBRARY:
                            if model == m.AuthorPreference:
                                require(row["feature"] in PREFERENCES)
                                if row["feature"] == "timezone":
                                    from .ops import zone

                                    zone(row["value_json"])
                            if "definition" in row:
                                from .flows import MODELS, check

                                require(isinstance(row["definition"], dict))
                                check(
                                    next(k for k, v in MODELS.items() if v == model),
                                    row["definition"],
                                )
                                sanitize_definition(model, row["definition"])
                        if model == m.Revision:
                            require(
                                isinstance(row["plain_text"], str)
                                and row["checksum"]
                                == digest(s.document(row["plain_text"], row["content_json"]))
                                and row["word_count"] == len("".join(row["plain_text"].split()))
                            )
                        if model == m.StudyReport:
                            coverage = row["coverage"]
                            if isinstance(coverage, dict):
                                require(
                                    set(coverage) - {"statistics"}
                                    == {"chapters", "completed_parts", "gaps"}
                                    and type(coverage["completed_parts"]) is int
                                    and coverage["completed_parts"] > 0
                                    and isinstance(coverage["gaps"], list)
                                )
                                if "statistics" in coverage:
                                    stats = coverage["statistics"]
                                    require(
                                        isinstance(stats, dict)
                                        and set(stats)
                                        == {
                                            "characters",
                                            "paragraphs",
                                            "sentences",
                                            "mean_sentence_length",
                                        }
                                        and all(
                                            type(stats[k]) is int and 0 <= stats[k] <= 2**31
                                            for k in ("characters", "paragraphs", "sentences")
                                        )
                                        and type(stats["mean_sentence_length"]) in (int, float)
                                        and stats["mean_sentence_length"]
                                        == round(
                                            stats["characters"] / max(1, stats["sentences"]), 2
                                        )
                                    )
                                for gap in coverage["gaps"]:
                                    require(
                                        set(gap) == {"chapter_key", "part_no", "status"}
                                        and type(gap["part_no"]) is int
                                        and gap["part_no"] > 0
                                        and gap["status"]
                                        in ("running", "failed", "queued", "uncertain", "cancelled")
                                    )
                                    UUID(gap["chapter_key"])
                                coverage = coverage["chapters"]
                            require(
                                isinstance(coverage, list) and len(coverage) == len(set(coverage))
                            )
                            for key in coverage:
                                UUID(key)
                        if model == m.StudyChapter and row["text_ref"] is not None:
                            require(digest(row["text_ref"]) == row["checksum"])
                        if model in (m.FactSource, m.StudyEvidence):
                            require(digest(row["quote"]) == row["checksum"])
        return pkg
    except (TypeError, ValueError, KeyError, AttributeError, ValidationError):
        raise Problem(422, "invalid_package") from None


def install(uid, pkg):
    result = {"projects": [], "studies": [], "notes": []}
    files = {
        key: store(
            uid,
            b64decode(obj["data"], validate=True),
            "text/plain; charset=" + obj["encoding"]
            if "encoding" in obj
            else "application/octet-stream",
        ).id
        for key, obj in pkg.files.items()
    }

    projects = {}

    def load(schema, group, where):
        ids = {r["id"]: uuid4() for rows in group.records.values() for r in rows}
        keys = {}
        for model, cols in schema.items():
            records = group.records[model._meta.db_table]
            if model == m.AgentVersion:
                from .agents import restore_definition

                heads = {}
                records = sorted(records, key=lambda r: int(r["version"]), reverse=True)
            for row in records:
                if (
                    model == m.AuthorPreference
                    and active(model, **where, feature=row["feature"]).exists()
                ):
                    continue
                values = {"id": ids[row["id"]]}
                for name in cols.split():
                    value = row[name]
                    field = model._meta.get_field(name)
                    if value is not None:
                        if name == "project_id":
                            value = projects[value]
                        elif name == "definition":
                            if model == m.AgentVersion and "skill_ids" in value:
                                value["skill_ids"] = [
                                    str(ids[x]) for x in value.get("skill_ids", [])
                                ]
                            if model == m.FlowVersion:
                                for node in value["nodes"]:
                                    for k in ("agent_version_id", "version_id"):
                                        if node.get(k):
                                            node[k] = str(ids[node[k]])
                        elif name == "current_anchor" and value.get("revision_id"):
                            value = value | {"revision_id": str(ids[value["revision_id"]])}
                        elif name == "file_id":
                            value = files[value]
                        elif name in ("operation_id", "definition_id", "chapter_key"):
                            value = keys.setdefault(value, uuid4())
                        elif name == "paragraph_id":
                            value = UUID(value)
                        elif name == "coverage":
                            if isinstance(value, list):
                                value = [str(keys[x]) for x in value]
                            else:
                                value = {
                                    "chapters": [str(keys[x]) for x in value["chapters"]],
                                    "completed_parts": value["completed_parts"],
                                    **(
                                        {"statistics": value["statistics"]}
                                        if "statistics" in value
                                        else {}
                                    ),
                                    "gaps": [
                                        {
                                            "chapter_key": str(keys[g["chapter_key"]]),
                                            "part_no": g["part_no"],
                                            "status": g["status"],
                                        }
                                        for g in value["gaps"]
                                    ],
                                }
                        elif name == "source_refs":
                            value = [str(ids[x]) for x in value]
                        elif field.get_internal_type() == "UUIDField":
                            value = ids[value]
                        else:
                            value = field.to_python(value)
                    values[name] = value
                if model == m.StyleProfile:
                    values.update(sample_refs=[], approval="pending")
                if model == m.MemoryDecision:
                    values["actor_id"] = uid
                if model == m.Finalization:
                    values["approved_by"] = uid
                if model == m.StudyRun:
                    key = uuid4().hex
                    task = add(
                        m.Task,
                        **where,
                        scope="study",
                        kind="study",
                        status="completed",
                        input_refs={"archived": True},
                        request_hash=digest(key),
                        idempotency_key=key,
                        available_at=now(),
                    )
                    values["task_id"] = task.id
                if model == m.FactSource:
                    rev = one(
                        m.Revision,
                        **where,
                        id=values["revision_id"],
                        chapter_id=values["chapter_id"],
                    )
                    require(
                        any(
                            p["id"] == str(values["paragraph_id"]) and values["quote"] in p["text"]
                            for p in rev.content_json
                        )
                    )
                if model == m.AgentVersion:
                    key = values["definition_id"]
                    if key not in heads:
                        heads[key] = restore_definition(uid, values)
                    require(heads[key].project_id == values["project_id"], 422, "invalid_package")
                add(model, **where, **values)

    try:
        for book in pkg.books:
            p, b = s.create_project(uid, book.title, book.synopsis, book.genre)
            extra = book.model_dump(include={"language", "status", "cover_base64"})
            book_settings.update(p, extra)
            if extra:
                change(p, **extra)
            if pkg.version == 3:
                require(book.source_id and book.source_id not in projects)
                projects[book.source_id] = p.id
            load(BOOK if pkg.version == 3 else V2_BOOK, book, scope(b))
            result["projects"].append(str(p.id))
        if pkg.libraries:
            load(LIBRARY, Container(title="library", records=pkg.libraries), {"owner_id": uid})
        for group in pkg.studies:
            st = add(m.Study, owner_id=uid, title=group.title, status="ready")
            load(STUDY, group, {"owner_id": uid, "study_id": st.id})
            result["studies"].append(str(st.id))
        for method in pkg.pending_styles:
            add(m.StyleProposal, owner_id=uid, method_text=method, status="pending")
        for note in pkg.notes:
            row = add(
                m.Asset,
                owner_id=uid,
                **note.model_dump(exclude={"file_id"}),
                file_id=files[note.file_id] if note.file_id else None,
                checksum=digest(note.body),
            )
            result["notes"].append(str(row.id))
    except (TypeError, ValueError, KeyError, AttributeError, ValidationError):
        raise Problem(422, "invalid_package") from None
    return result
