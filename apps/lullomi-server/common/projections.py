"""按路由列举公开投影。只从已选字段推断标量类型，新增数据库列不会自动公开。"""

from django.db import models

from domains import models as m

TEXT = {"type": "string"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}
ID = {"type": "string", "format": "uuid"}
TIME = {"type": "string", "format": "date-time"}
OBJECT = {"type": "object", "additionalProperties": True}


def nullable(schema):
    return schema | {"type": [schema["type"], "null"]}


def array(item):
    return {"type": "array", "items": item}


def ref(name):
    return {"$ref": "#/components/schemas/" + name}


def record(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [k for k in properties if k not in optional],
    }


def page(item):
    return record({"items": array(item), "next_cursor": nullable(INT)})


def columns(model, names="", **extra):
    result = {}
    for name in ("id lock_version " + names).split():
        field = model._meta.get_field(name)
        if isinstance(field, models.UUIDField):
            kind = ID
        elif isinstance(field, models.DateTimeField):
            kind = TIME
        elif isinstance(field, models.IntegerField):
            kind = INT
        elif isinstance(field, models.BooleanField):
            kind = BOOL
        elif isinstance(field, models.JSONField):
            kind = OBJECT
        elif isinstance(field, (models.TextField, models.CharField, models.DecimalField)):
            kind = TEXT
        else:
            raise TypeError(f"未声明的响应类型 {model.__name__}.{name}")
        result[name] = nullable(kind) if field.null else kind
    return result | extra


def projections(schemas):
    operations = {}

    def bind(keys, name):
        for key in keys.split():
            oid = key if "." not in key else "domains_" + key.replace(".", "_")
            if oid in operations:
                raise ValueError(oid)
            operations[oid] = name

    def expose(keys, name, properties, *, pages="", optional=()):
        if name in schemas:
            raise ValueError(name)
        schemas[name] = record(properties, optional)
        bind(keys, name)
        if pages:
            schemas[name + "Page"] = page(ref(name))
            bind(pages, name + "Page")
        return ref(name)

    expose(
        "config_urls_live config_urls_ready resources.style_decision",
        "StatusResult",
        {"status": TEXT},
    )
    expose(
        "resources.resource_restore resources.resource_enable",
        "AssetChange",
        columns(m.Asset, "title kind is_deleted is_enabled"),
    )
    trash_fields = "title is_deleted deleted_at "
    expose(
        "",
        "TrashProject",
        columns(m.Project, trash_fields + "status main_branch_id", chapter_count=INT),
    )
    expose(
        "",
        "TrashChapter",
        columns(
            m.Chapter,
            trash_fields + "project_id branch_id chapter_kind volume_id",
            order_version=INT,
            project_title=TEXT,
            can_restore=BOOL,
        ),
    )
    expose("", "TrashAsset", columns(m.Asset, trash_fields + "kind"))
    schemas["TrashPage"] = page(
        {"oneOf": [ref("TrashProject"), ref("TrashChapter"), ref("TrashAsset")]}
    )
    bind("trash.trash", "TrashPage")
    expose(
        "accounts.sign_out accounts.update_password accounts.recover accounts.verify accounts.reset accounts.revoke_invite accounts.revoke_device connections.delete_connection connections.test_connection story.revoke_fact story.unlink_outline edit.delete_annotation edit.unprotect studies.delete resources.resource_delete resources.revoke_grant api.remove_project files.cancel_import",
        "Acknowledged",
        {"ok": BOOL},
    )
    from domains.automation import FEATURES, PRESETS

    modes = {k: {"type": "string", "enum": ["inherit", "on", "off"]} for k in FEATURES}
    schemas["AutomaticPolicy"] = record(
        {
            "preset": {"type": "string", "enum": list(PRESETS)},
            "overrides": record(modes),
            "effective": record(
                dict.fromkeys(FEATURES, BOOL) | {"review": {"enum": [True, False, "workflow"]}}
            ),
            "local_proofreading": BOOL,
            "model_profile_id": nullable(ID),
            "extraction_model_id": nullable(ID),
        }
    )
    expose(
        "automation.assistance",
        "AssistanceResult",
        {"task_id": nullable(ID), "reason": nullable(TEXT), "features": array(TEXT)},
    )
    expose("accounts.rotate", "RecoveryCode", {"code": TEXT})
    expose(
        "",
        "InviteInfo",
        columns(m.Invite, "created_at expires_at redeemed_at revoked_at"),
        pages="accounts.invites",
    )
    expose("accounts.invite", "InviteResult", {"id": ID, "code": TEXT})
    expose(
        "accounts.me accounts.edit_profile accounts.preferences",
        "AuthorProfile",
        columns(
            m.Account, "username display_name email email_verified_at is_staff", preferences=OBJECT
        ),
    )
    expose(
        "",
        "DeviceInfo",
        columns(m.DeviceSession, "device_label trusted last_seen revoked_at"),
        pages="accounts.devices",
    )
    expose(
        "accounts.get_policy accounts.update_policy",
        "SiteOptions",
        columns(
            m.SitePolicy,
            "registration_mode verify_email mail_reset worker_limit upload_bytes storage_bytes resource_profile retention",
            backup_configured=BOOL,
            backup_time_utc=TEXT,
            recommendation=record(
                {
                    "cpu_cores": nullable(INT),
                    "memory_mib": nullable(INT),
                    "resource_profile": nullable(TEXT),
                    "worker_limit": nullable(INT),
                }
            ),
        ),
    )
    expose(
        "",
        "AuthorInfo",
        columns(m.Account, "username display_name is_enabled is_staff created_at"),
        pages="accounts.authors",
    )
    expose("accounts.author_access", "AuthorAccess", columns(m.Account, "is_enabled"))
    expose(
        "",
        "AuditInfo",
        columns(m.AuditEvent, "actor_id action target_id outcome request_id occurred_at"),
        pages="accounts.audit_log",
    )
    profile = expose(
        "connections.edit_profile",
        "ModelProfileInfo",
        columns(
            m.ModelProfile,
            "model_name input_price output_price currency",
            settings=ref("ModelSettings"),
        ),
    )
    expose(
        "",
        "ConnectionInfo",
        columns(
            m.ModelConnection,
            "name endpoint protocol tested_at endpoint_version authorized_version",
            secret_configured=BOOL,
            profiles=array(profile),
        ),
        pages="connections.connections",
    )
    expose(
        "connections.replace_target connections.authorize_target",
        "ConnectionTarget",
        columns(m.ModelConnection, "endpoint protocol endpoint_version authorized_version"),
    )
    expose(
        "files.compare",
        "ImportMatches",
        {"items": array(record({"title": TEXT, "matches": array(ID)}))},
    )
    expose("", "BranchInfo", columns(m.Branch, "name order_version"), pages="api.branches")
    expose("api.new_volume", "VolumeInfo", columns(m.Volume, "title sort_key"), pages="api.volumes")
    for suffix, model, names in [
        ("volumes", m.Volume, "title sort_key"),
        ("chapters", m.Chapter, "title volume_id sort_key chapter_kind display_number"),
    ]:
        expose(
            " ".join(x + "_" + suffix for x in ("patch", "delete", "restore", "enable")),
            model.__name__ + "Change",
            columns(model, names + " is_deleted is_enabled", order_version=INT),
        )
    hit = expose(
        "",
        "SearchHit",
        {
            "id": ID,
            "title": TEXT,
            "before": TEXT,
            "after": TEXT,
            "match": TEXT,
            "start": INT,
            "end": INT,
            "revision_id": ID,
            "paragraph_id": ID,
            "paragraph": INT,
            "page": INT,
            "is_draft": BOOL,
            "is_final": BOOL,
        },
        optional=("revision_id", "paragraph_id", "paragraph", "page", "is_draft", "is_final"),
    )
    expose(
        "search.results",
        "SearchResults",
        {
            "items": array(hit),
            "next_cursor": nullable(INT),
            "counts": record({key: INT for key in ("text", "entity", "world", "asset")}),
        },
    )
    revision = columns(m.Revision, "seq origin word_count created_at")
    expose("", "RevisionInfo", revision, pages="api.revisions")
    expose(
        "api.revision_detail",
        "RevisionDetail",
        revision
        | {"plain_text": TEXT, "content_json": schemas["Draft"]["properties"]["content_json"]},
    )
    expose("", "ManuscriptMatch", columns(m.Revision, "chapter_id plain_text"), pages="api.search")
    expose(
        "tasks.merge_candidates",
        "MergedDraft",
        {
            "draft": ref("Draft"),
            "finalization_id": nullable(ID),
            "extraction_task_id": nullable(ID),
            "extraction_error": TEXT,
        },
        optional=("extraction_error",),
    )
    bind(
        "api.read_draft api.write_draft api.restore_revision api.revoke tasks.apply_suggestion ops.apply_review",
        "Draft",
    )
    bind(
        "tasks.action studies.control study_pause study_resume study_cancel study_retry",
        "TaskSnapshot",
    )
    expose(
        "",
        "TaskInfo",
        columns(m.Task, "kind chapter_id status generation queue_reason updated_at"),
        pages="tasks.task_list",
    )
    expose(
        "",
        "TraceEntry",
        columns(m.NodeRun, "generation node_path round_no attempt status created_at updated_at"),
        pages="tasks.trace",
    )
    expose(
        "",
        "NotificationInfo",
        columns(
            m.Notification,
            "task_id event_seq created_at read_at",
            event_kind=nullable(TEXT),
            kind=nullable(TEXT),
            project_id=nullable(ID),
            study_id=nullable(ID),
            chapter_id=nullable(ID),
        ),
        pages="tasks.notifications",
    )
    expose("tasks.read_notification", "ReadNotification", columns(m.Notification, "read_at"))
    expose(
        "tasks.reject_candidate", "RejectedCandidate", columns(m.Suggestion, "status base_revision")
    )
    expose(
        "flows.validate_flow flows.validate_version", "FlowGroups", {"groups": array(array(TEXT))}
    )
    expose("flows.debug", "NodePreview", {"node": OBJECT, "inputs": array(TEXT), "mode": TEXT})
    expose(
        "flows.simulate", "ControlPreview", {"mode": TEXT, "state": TEXT, "matched": nullable(BOOL)}
    )
    expose("flows.debug_node flows.skill_test", "SampleTask", {"task_id": ID, "mode": TEXT})
    definition = columns(
        m.SkillVersion, "title definition definition_id schema_version version project_id"
    )
    expose(
        "new_skills version_skills documents.upload_skill resources.skill resources.import_skill resources.install",
        "SkillDetail",
        definition,
        pages="list_skills",
    )
    expose(
        "presets.proofreading",
        "Proofreading",
        {
            "revision_id": ID,
            "truncated": BOOL,
            "items": array(record({"start": INT, "end": INT, "kind": TEXT})),
        },
    )
    expose(
        "new_workflows version_workflows presets.create_preset",
        "WorkflowDetail",
        definition,
        pages="list_workflows",
    )
    expose(
        "resources.install_workflow resources.import_workflow resources.bind_workflow",
        "WorkflowBinding",
        definition | {"requires_binding": BOOL},
    )
    expose(
        "documents.upload_document", "DocumentInfo", columns(m.Asset, "title body file_id checksum")
    )

    expose(
        "memory.world",
        "WorldInfo",
        columns(m.World, "name rules description"),
        pages="memory.worlds",
    )
    expose(
        "memory.entity_type memory.type_revision",
        "EntityTypeInfo",
        columns(m.EntityType, "definition_id version name schema_json world_id"),
        pages="memory.type_list memory.type_versions",
    )
    fact = columns(m.Fact, "kind body status origin importance")
    expose("memory.manual", "ManualFact", fact)
    expose(
        "", "FactInfo", fact | {"policy_version": INT, "batch_allowed": BOOL}, pages="story.facts"
    )
    expose("story.batch_decisions", "FactBatchResult", {"count": INT, "status": TEXT})
    expose("story.fact_decision", "FactDecision", fact | {"decision_id": ID})
    expose(
        "",
        "FactEvidence",
        columns(m.FactSource, "chapter_id revision_id paragraph_id quote"),
        pages="memory.sources",
    )
    expose(
        "memory.preview",
        "AnalysisPlan",
        {
            "preview_hash": TEXT,
            "config": TEXT,
            "items": array(record({"chapter_id": ID, "revision_id": ID, "reused": BOOL})),
            "reused": INT,
        },
    )
    expose(
        "",
        "AnalysisProgress",
        columns(
            m.AnalysisItem,
            "chapter_id revision_id status",
            revision_seq=nullable(INT),
            proposal_count=nullable(INT),
            missing_evidence_count=nullable(INT),
        ),
        pages="memory.items",
    )
    expose(
        "memory.question_preview",
        "QuestionPlan",
        {
            "order_version": INT,
            "sources": array(ID),
            "preview_id": TEXT,
            "target": nullable(
                record({"endpoint": TEXT, "model_name": TEXT, "settings": ref("ModelSettings")})
            ),
        },
    )
    evidence = record(
        columns(m.AnswerEvidence, "chapter_id revision_id paragraph_id range_start range_end quote")
    )
    expose(
        "memory.ask memory.get_answer memory.task_answer",
        "AnswerResult",
        columns(
            m.QuestionScope,
            "question answer status task_id through_chapter_id viewpoint_id",
            question_id=ID,
            unknown=BOOL,
            evidence=array(evidence),
        ),
    )
    expose("memory.note_answer", "SavedNote", columns(m.Asset, "title body"))
    for key, model, names, more, pages in [
        (
            "entity",
            m.Entity,
            "world_id type_id name normalized attributes locked",
            "memory.upgrade_fields",
            "",
        ),
        (
            "outline",
            m.OutlineNode,
            "parent_id chapter_id title kind position body locked revision_no status",
            "planning.outline planning.save_outline planning.restore_outline",
            "",
        ),
        ("plotline", m.Plotline, "title summary status", "", ""),
        ("foreshadow", m.Foreshadow, "title status planned_chapter_id note", "", ""),
    ]:
        expose(
            f"create_{key} update_{key} {more}",
            model.__name__ + "Info",
            columns(model, names),
            pages=f"list_{key} {pages}",
        )
    policy = expose(
        "story.memory_policy_put", "PolicyInfo", columns(m.MemoryPolicy, "fact_kind mode version")
    )
    expose("story.memory_policy", "MemoryPolicies", {"items": array(policy)})
    expose(
        "story.handoff_create story.handoff_detail",
        "HandoffInfo",
        columns(
            m.ChapterHandoff,
            "chapter_id revision_id status summary author_notes approved_at",
            pending_items=array(TEXT),
            source_refs=array(ID),
        ),
        pages="story.handoffs",
    )
    expose(
        "story.handoff_decide", "HandoffDecision", columns(m.ChapterHandoff, "status approved_at")
    )
    state = columns(m.EntityState, "state_json event_id source_id valid_from valid_to")
    expose(
        "story.entity_state",
        "StateHistory",
        {
            "entity": record(columns(m.Entity, "name attributes locked")),
            "states": array(record(state)),
        },
    )
    expose("story.record_state", "RecordedState", state | {"entity_id": ID})
    expose(
        "story.learn",
        "CharacterKnowledge",
        columns(m.Knowledge, "fact_id learned_at belief"),
        pages="story.knowledge",
    )
    expose("story.link_outline", "OutlineLink", columns(m.PlotlineLink, "plotline_id outline_id"))
    expose(
        "",
        "LinkedOutline",
        schemas["OutlineNodeInfo"]["properties"] | {"link_id": ID},
        pages="story.plot_outlines",
    )
    event = columns(m.ForeshadowEvent, "chapter_id revision_id action note")
    expose("story.add_plot_event", "PlotEventResult", event)
    expose("", "PlotEventInfo", event | {"current": BOOL}, pages="story.plot_events")
    expose(
        "",
        "PlanningInfo",
        columns(m.PlanningItem, "mode outline_id proposal status locked"),
        pages="planning.plans",
    )
    schemas["PlanningResult"] = {
        "oneOf": [record(columns(m.PlanningItem, "mode proposal status")), record({"task_id": ID})]
    }
    bind("planning.propose", "PlanningResult")
    expose("planning.compose_plan", "ComposedPlan", columns(m.PlanningItem, "mode proposal status"))
    expose("planning.redo_plan", "RegenerationTask", {"task_id": ID})
    expose(
        "planning.decide_plan",
        "PlanningDecision",
        columns(m.PlanningItem, "mode outline_id status locked"),
    )
    expose("planning.add_alias", "EntityAlias", columns(m.Alias, "entity_id alias"))
    expose(
        "planning.find_entities",
        "StoryMatches",
        {
            "entities": page(record(columns(m.Entity, "name world_id type_id attributes"))),
            "facts": page(record(columns(m.Fact, "kind body origin"))),
        },
    )

    expose(
        "",
        "AnnotationInfo",
        columns(
            m.Annotation,
            "kind body status revision_id paragraph_id range_start range_end current_revision_id current_anchor",
        ),
        pages="edit.annotations",
    )
    expose("edit.annotate ops.cancel_deletion", "StatusChange", columns(m.Annotation, "status"))
    expose("edit.rebind", "AnnotationBinding", columns(m.Annotation, "body current_anchor status"))
    expose(
        "edit.create_snapshot",
        "SnapshotCreated",
        columns(m.Snapshot, "manifest_hash order_version"),
    )
    expose(
        "",
        "SnapshotInfo",
        columns(m.Snapshot, "reason order_version manifest_hash created_at"),
        pages="edit.snapshots",
    )
    expose(
        "edit.preview replacementPreview",
        "EditPreview",
        {
            "id": ID,
            "affected": array(record({"id": ID, "etag": TEXT, "count": INT})),
            "preview": TEXT,
        },
    )
    expose(
        "edit.commit replacementCommit", "EditResult", {"operation_id": ID, "order_version": INT}
    )
    expose(
        "",
        "ChapterOperationInfo",
        columns(m.ChapterOperation, "kind created_at inverse_of", affected_ids=array(ID)),
        pages="edit.operation_history",
    )
    expose("edit.undo", "UndoResult", {"operation_id": ID})
    expose(
        "edit.workspace edit.put_workspace",
        "WorkspaceInfo",
        columns(m.WorkspaceState, "layout_key state_json"),
        optional=("id", "lock_version"),
    )
    expose("edit.diff", "DraftDiff", {"changes": array(TEXT), "revision_id": ID})
    expose("edit.undo_preview", "UndoPreview", {"affected_ids": array(ID), "can_undo": BOOL})
    expose(
        "edit.snapshot_preview",
        "SnapshotDiff",
        {
            "removed": array(ID),
            "restored": array(ID),
            "changed": array(ID),
            "story_changed": BOOL,
            "directory_changed": BOOL,
            "titles": {
                "type": "object",
                "additionalProperties": record(
                    {"current": nullable(TEXT), "target": nullable(TEXT)}
                ),
            },
            "counts": record(
                dict.fromkeys(
                    ("chapters", "finals", "volumes", "entities", "worlds", "outlines", "accepted"),
                    record({"current": INT, "target": INT}),
                )
            ),
            "needs_review": INT,
            "preview": TEXT,
        },
    )
    expose(
        "edit.restore_snapshot",
        "SnapshotRestored",
        {"before_snapshot_id": ID, "order_version": INT},
    )
    expose(
        "edit.protect",
        "ProtectedText",
        columns(m.ProtectedRange, "revision_id paragraph_id range_start range_end reason"),
        pages="edit.protections",
    )

    expose(
        "studies.upload",
        "StudyUpload",
        {"study_id": ID, "version_id": ID, "title": TEXT, "manifest": array(ref("ImportBoundary"))},
    )
    expose("", "StudyInfo", columns(m.Study, "title status created_at"), pages="studies.studies")
    expose(
        "studies.detail",
        "StudyDetail",
        columns(
            m.Study,
            "title status",
            version_id=ID,
            source_available=BOOL,
            chapters=array(record(columns(m.StudyChapter, "chapter_key ordinal title checksum"))),
        ),
    )
    expose(
        "studies.original_manifest",
        "StudySource",
        {"version_id": ID, "chapters": array(ref("ImportBoundary")), "lines": array(TEXT)},
    )
    expose("studies.revise", "RevisedStudy", {"version_id": ID})
    expose(
        "",
        "StudyRunInfo",
        columns(
            m.StudyRun,
            "task_id version_id scope template_version_id dimensions config_hash created_at",
            status=TEXT,
            partial=BOOL,
            source_available=BOOL,
            source_version=INT,
            selected_count=INT,
            covered_count=nullable(INT),
            report_generation=nullable(INT),
            report_generations=array(INT),
        ),
        pages="studies.runs",
    )
    expose(
        "studies.preview",
        "StudyPreview",
        {
            "version_id": ID,
            "model_profile_id": ID,
            "endpoint_version": INT,
            "keys": array(ID),
            "source_characters": INT,
            "dims": {"type": "object", "additionalProperties": TEXT},
            "endpoint": TEXT,
            "model_name": TEXT,
            "segmentation": TEXT,
            "templates": OBJECT,
            "preview_id": TEXT,
        },
    )
    expose(
        "studies.state",
        "StudyProgress",
        schemas["TaskSnapshot"]["properties"]
        | {
            "chapters": array(record({"chapter_key": ID, "ordinal": INT, "title": TEXT})),
            "items": array(record({"chapter_key": ID, "part_no": INT, "status": TEXT})),
        },
    )
    reading = expose(
        "",
        "ReadingFinding",
        {
            "dimension": TEXT,
            "claim": TEXT,
            "exercise": nullable(TEXT),
            "kind": TEXT,
            "quote": nullable(TEXT),
            "range_start": nullable(INT),
            "range_end": nullable(INT),
        },
    )
    expose(
        "studies.progress",
        "ReadingProgress",
        {
            "generation": INT,
            "items": array(record({"chapter_key": ID, "part_no": INT, "findings": array(reading)})),
            "next_cursor": nullable(INT),
        },
    )
    expose("studies.notes", "StudyNote", {"asset_id": ID})
    expose(
        "studies.dimension",
        "DimensionInfo",
        columns(m.StudyDimension, "name question output_schema version example"),
        pages="studies.dimensions",
    )
    expose(
        "studies.template",
        "TemplateInfo",
        columns(m.StudyTemplate, "title version"),
    )
    expose(
        "",
        "TemplateWithDimensions",
        columns(m.StudyTemplate, "title version definition_id", dimension_ids=array(ID)),
        pages="studies.templates",
    )
    expose(
        "studies.new_template_version",
        "TemplateVersion",
        columns(m.StudyTemplate, "title version definition_id"),
    )
    expose("studies.export_report", "ReportExport", {"id": ID, "file_id": ID, "expires_at": TIME})
    expose("review.checks", "AvailableChecks", {"items": array(TEXT)})
    expose(
        "review.review_preview", "BatchReviewPlan", {"preview_hash": TEXT, "chapter_ids": array(ID)}
    )
    expose("review.batch_review", "BatchReviewTask", {"task_id": ID, "total": INT})
    expose(
        "",
        "ReviewInfo",
        columns(
            m.ReviewIssue,
            "task_id chapter_id revision_id kind evidence_refs severity disposition reason",
        ),
        pages="ops.reviews",
    )
    expose(
        "ops.review_decision",
        "ReviewDecision",
        columns(m.ReviewIssue, "disposition reason severity kind"),
    )
    usage = {
        "calls": INT,
        "input_tokens": nullable(INT),
        "output_tokens": nullable(INT),
        "unknown_amounts": INT,
        "amounts": array(record({"currency": TEXT, "basis": TEXT, "amount": TEXT})),
    }
    expose(
        "ops.usage",
        "UsageReport",
        usage
        | {
            "timezone": TEXT,
            "groups": array(record(usage | {"group_id": nullable(ID), "label": TEXT})),
        },
        optional=("groups",),
    )
    queue = expose(
        "ops.release_queue ops.configure_queue",
        "ReleaseQueue",
        {
            "queue_version": INT,
            "etag": TEXT,
            "inventory": INT,
            "inventory_days": nullable(INT),
            "next_chapter_id": nullable(ID),
            "continuous_chapters": array(ID),
            "finalized_ids": array(ID),
            "continuous_days": nullable(INT),
            "blocked_reason": nullable(TEXT),
            "published_count": INT,
            "chapter_ids": array(nullable(ID)),
        },
    )
    goal = {"target": nullable(INT), "metric": TEXT, "period": TEXT}
    expose(
        "ops.statistics",
        "WritingStatistics",
        {
            "timezone": TEXT,
            "goals": array(record(goal)),
            "today_net": INT,
            "week_net": INT,
            "month_net": INT,
            "today_delta": record({"manual": INT, "ai": INT, "removed": INT}),
            "draft_chapters": INT,
            "review_chapters": INT,
            "inventory_words": INT,
            "daily": array(record({"date": TEXT, "manual": INT, "ai": INT, "removed": INT})),
            "chapters": INT,
            "finalized_chapters": INT,
            "draft_words": INT,
            "writing_delta": record({"manual": INT, "ai": INT, "removed": INT}),
            "net": INT,
            "model_usage": record(usage),
            "release": queue,
        },
    )
    expose("ops.goal", "WritingGoalInfo", columns(m.WritingGoal, "period metric target"))
    expose(
        "ops.release",
        "ReleaseInfo",
        columns(
            m.ReleaseRecord,
            "channel revision_id published_at marked_at queue_version position note",
        ),
    )
    expose(
        "",
        "ReleaseHistory",
        columns(
            m.ReleaseRecord,
            "chapter_id channel revision_id published_at marked_at queue_version position note",
        ),
        pages="ops.releases",
    )
    expose(
        "ops.release_preview",
        "ReleasePreview",
        {"chapter_id": ID, "revision_id": ID, "plain_text": TEXT, "previous_tail": nullable(TEXT)},
    )
    expose(
        "ops.storage",
        "StorageUsage",
        {
            "used_bytes": INT,
            "upload_limit_bytes": INT,
            "by_media_type": array(record({"media_type": TEXT, "bytes": INT})),
            "queue": array(record({"queue_reason": nullable(TEXT), "count": INT})),
            "limit_bytes": INT,
            "available_bytes": INT,
            "queued_tasks": INT,
        },
    )
    expose(
        "ops.deletion_preview",
        "DeletionPreview",
        columns(
            m.DeletionRequest,
            "impact_version impact status",
            request_id=ID,
            backup_retention=OBJECT,
            notice=TEXT,
        ),
    )
    expose("ops.deletion_confirm", "DeletionResult", {"status": TEXT, "purge_pending": BOOL})
    expose(
        "",
        "JobInfo",
        columns(m.Task, "scope kind status queue_reason created_at"),
        pages="ops.jobs",
    )
    entries = array(
        record({"status": TEXT, "files": INT, "automatic": BOOL}, ("files", "automatic"))
    )
    expose(
        "ops.make_backup",
        "BackupScheduled",
        columns(m.BackupManifest, "created_at", entries=entries),
    )
    expose(
        "",
        "BackupInfo",
        columns(m.BackupManifest, "created_at verified_at", entries=entries),
        pages="ops.backups",
    )
    expose(
        "transfer.export_status",
        "ExportStatus",
        columns(m.ExportJob, "scope manifest_id file_id status expires_at"),
    )
    expose(
        "transfer.preview projectRestorePreview",
        "RestorePreview",
        {
            "restore_id": ID,
            "titles": array(TEXT),
            "book_counts": nullable(
                record(
                    {
                        key: INT
                        for key in (
                            "chapters",
                            "words",
                            "revisions",
                            "finals",
                            "entities",
                            "worlds",
                            "outlines",
                            "annotations",
                            "facts",
                        )
                    }
                )
            ),
            "duplicates": array(TEXT),
            "notes": INT,
            "pending_styles": INT,
            "duplicate_notes": array(TEXT),
            "duplicate_studies": array(TEXT),
            "library_counts": {"type": "object", "additionalProperties": INT},
            "requires_binding": array(TEXT),
            "studies": INT,
            "files": INT,
            "missing_study_sources": INT,
        },
    )
    expose(
        "transfer.restore_status",
        "RestoreStatus",
        columns(m.RestoreJob, "mode status restore_mapping completed_at"),
    )

    expose(
        "",
        "StyleProposalInfo",
        columns(m.StyleProposal, "method_text status project_id approved_version"),
        pages="resources.style_proposals",
    )
    expose(
        "resources.resource_create resources.resource_update",
        "AssetInfo",
        columns(m.Asset, "title kind body checksum source_label", tags=array(TEXT)),
        pages="resources.resources",
    )
    expose(
        "resources.grant",
        "ResourcePermission",
        columns(m.ResourceGrant, "project_id asset_id revoked_at"),
    )
    expose(
        "resources.style_create",
        "StyleInfo",
        columns(
            m.StyleProfile, "scene version method_text approval approved_at", sample_refs=array(ID)
        ),
        pages="resources.styles",
    )
    expose(
        "resources.style_approve",
        "StyleApproval",
        columns(m.StyleProfile, "scene version approval approved_at"),
    )
    expose(
        "documents.preview_skill",
        "SkillPreview",
        {"definition": OBJECT, "excluded": array(TEXT)},
    )
    expose("resources.zip_skill", "SkillArchive", {"archive": TEXT})
    expose(
        "",
        "SubmissionHistory",
        columns(m.Submission, "kind title status source_version created_at reviewed_at note"),
        pages="resources.my_submissions",
    )
    expose(
        "resources.export_skill resources.export_workflow",
        "DefinitionPackage",
        {"title": TEXT, "definition": OBJECT},
    )
    expose(
        "resources.submit_skill resources.submit_workflow",
        "SubmissionInfo",
        columns(m.Submission, "kind title status source_version"),
    )
    expose(
        "",
        "PendingSubmission",
        columns(m.Submission, "kind title sanitized_package created_at reviewed_at note status"),
        pages="resources.submissions",
    )
    expose("resources.decide", "ModerationResult", columns(m.Submission, "status reviewed_at"))
    expose(
        "",
        "PublicInfo",
        columns(m.PublicResource, "title version package"),
        pages="resources.public_skills resources.public_workflows",
    )
    expose("resources.propose", "ProposedStyle", columns(m.StyleProposal, "status method_text"))
    expose(
        "",
        "PassageMatch",
        {"asset_id": ID, "checksum": TEXT, "page": INT, "paragraph": INT, "text": TEXT},
        pages="resources.search_resources",
    )
    expose("resources.analyze_resource", "ResourceTask", {"task_id": ID, "passages": INT})
    return operations


def request_projections(schemas):
    requests = {
        "domains_resources_export_skill": ref("SkillSelection"),
        "domains_resources_submit_skill": ref("SkillSelection"),
    }

    def body(oid, name, props, required=()):
        schemas[name] = {"type": "object", "properties": props, "additionalProperties": False}
        if required:
            schemas[name]["required"] = list(required)
        requests[oid] = ref(name)

    from domains.automation import FEATURES, PRESETS

    preference = {"not": {"type": "null"}}
    body(
        "domains_accounts_preferences",
        "AuthorPreferences",
        {
            "theme": preference,
            "layout": preference,
            "auto_trigger": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "preset": {"type": "string", "enum": list(PRESETS)},
                    "switches": {
                        "type": "object",
                        "properties": dict.fromkeys(FEATURES, BOOL),
                        "additionalProperties": False,
                    },
                },
            },
            "writing_mode": preference,
            "timezone": TEXT,
            "default_model": nullable(ID),
            "external_allowed": BOOL,
        },
    )
    body(
        "domains_api_update_project",
        "BookChanges",
        {
            "title": TEXT,
            "synopsis": nullable(TEXT),
            "genre": nullable(TEXT),
            "status": {"type": "string", "enum": ["active", "paused", "completed"]},
            "language": {"type": "string", "enum": ["zh-Hans", "zh-Hant", "en", "ja", "ko"]},
            "cover_base64": nullable(TEXT),
            "word_target": nullable(INT) | {"minimum": 1, "maximum": 2**53 - 1},
            "writer_model_id": nullable(ID),
            "review_model_id": nullable(ID),
            "external_allowed": BOOL,
            "auto_trigger": {
                "type": "object",
                "properties": schemas["AutomaticPolicy"]["properties"]["overrides"]["properties"],
                "additionalProperties": False,
            },
        },
    )
    body(
        "domains_resources_resource_update",
        "AssetChanges",
        {"title": TEXT, "body": TEXT, "tags": array(TEXT), "source_label": nullable(TEXT)},
    )
    body(
        "domains_story_fact_decision",
        "FactReview",
        {
            "status": {"type": "string", "enum": ["accepted", "rejected", "revoked", "pending"]},
            "fact_id": ID,
            "lock_version": INT,
            "body": TEXT,
            "reason": TEXT,
        },
        ("fact_id", "status"),
    )
    body(
        "domains_story_handoff_decide",
        "HandoffReview",
        {
            "status": {"type": "string", "enum": ["approved", "rejected", "stale"]},
            "lock_version": INT,
        },
        ("status",),
    )
    for key, model in [
        ("entity", "Entity"),
        ("outline", "OutlineNode"),
        ("plotline", "Plotline"),
        ("foreshadow", "Foreshadow"),
    ]:
        properties = {
            k: v
            for k, v in schemas[model + "Info"]["properties"].items()
            if k not in ("id", "lock_version", "normalized", "revision_no")
        }
        required = ("name", "type_id", "world_id") if key == "entity" else ("title",)
        body("update_" + key, model + "Changes", properties | {"lock_version": INT})
        body("create_" + key, model + "Create", properties, required)
        direct = requests["create_" + key]
        requests["create_" + key] = {"oneOf": [direct, record({"data": direct})]}
    return requests
