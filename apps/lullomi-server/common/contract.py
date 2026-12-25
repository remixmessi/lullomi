"""给自动生成的请求定义补充通用响应、请求头和流式协议。"""

from ninja import NinjaAPI

from .projections import projections, request_projections

IDEMPOTENT = {
    "templates_install_team",
    "agent_action",
    "compose_plan",
    "discuss",
    "stop_discussion",
    "remove_discussion",
    "queue_discussion",
    "confirm_book",
    "redo_plan",
    "rolling",
    "restore_outline",
    "type_revision",
    "upgrade_fields",
    "test_connection",
    "add_profile",
    "skill_test",
    "analyze_resource",
    "release",
    "write_draft",
    "create_task",
    "assistance",
    "apply_suggestion",
    "merge_candidates",
    "apply_review",
    "restore_revision",
    "finalize",
    "commit",
    "export",
    "export_personal",
    "analyze",
    "ask",
    "start",
    "restore",
    "action",
    "create_snapshot",
    "restore_snapshot",
    "undo",
    "batch_review",
    "batch_decisions",
    "debug_node",
    "export_report",
    "make_backup",
    "decide_plan",
    "control",
}


class ContractAPI(NinjaAPI):
    def get_openapi_schema(self, *args, **kwargs):
        result = super().get_openapi_schema(*args, **kwargs)
        schemas = result["components"]["schemas"]

        def object_schema(names):
            return {"type": "object", "properties": {k: {"type": v} for k, v in names.items()}}

        schemas["ApiError"] = object_schema(
            {"code": "string", "message": "string", "request_id": "string", "retryable": "boolean"}
        )
        schemas["Draft"] = object_schema(
            {
                "chapter_id": "string",
                "revision_id": "string",
                "plain_text": "string",
                "word_count": "integer",
                "lock_version": "integer",
                "etag": "string",
            }
        )
        schemas["Draft"]["properties"].update(
            final_id={"type": ["string", "null"]},
            content_json={
                "type": "array",
                "items": object_schema({"id": "string", "text": "string"}),
            },
        )
        responses = core_responses(schemas) | projections(schemas)
        requests = request_projections(schemas)
        for path, methods in result["paths"].items():
            for method, op in methods.items():
                oid = op["operationId"]
                name = oid.split("_", 2)[-1]
                params = op.setdefault("parameters", [])

                def header(key, required=True, params=params):
                    params.append(
                        {
                            "name": key,
                            "in": "header",
                            "required": required,
                            "schema": {"type": "string"},
                        }
                    )

                if method not in ("get", "head"):
                    header("X-CSRFToken")
                if (
                    name in IDEMPOTENT
                    or oid in ("domains_planning_propose", "domains_connections_edit_profile")
                    or oid in ("replacementCommit", "projectRestoreCommit")
                    or oid.startswith("study_")
                    and method == "post"
                ):
                    header("Idempotency-Key")
                if oid in ("new_agents", "version_agents") or name in (
                    "new_project",
                    "new_chapter",
                    "submit_skill",
                    "submit_workflow",
                ):
                    header("Idempotency-Key", False)
                if oid in (
                    "domains_api_update_project",
                    "domains_api_remove_project",
                    "domains_files_cancel_import",
                    "domains_api_restore_project",
                    "domains_api_enable_project",
                    "domains_resources_resource_delete",
                    "domains_resources_resource_restore",
                    "domains_resources_resource_enable",
                ):
                    header("If-Match", False)
                if oid in (
                    "domains_api_cancel_empty_import_project",
                    "domains_discussions_remove_discussion",
                ):
                    header("If-Match")
                if name in (
                    "write_draft",
                    "apply_suggestion",
                    "merge_candidates",
                    "apply_review",
                    "restore_revision",
                    "finalize",
                    "revoke",
                    "configure_queue",
                    "protect",
                    "unprotect",
                    "revise",
                ) or oid.startswith(
                    (
                        "patch_chapters",
                        "enable_chapters",
                        "restore_chapters",
                        "delete_chapters",
                        "patch_volumes",
                        "enable_volumes",
                        "restore_volumes",
                        "delete_volumes",
                    )
                ):
                    header("If-Match")
                response = op["responses"]
                code = next(iter(response))
                success = response[code]
                if oid in (
                    "domains_tasks_events",
                    "domains_studies_events",
                    "domains_discussions_events",
                ):
                    header("Last-Event-ID", False)
                    success["content"] = {"text/event-stream": {"schema": {"type": "string"}}}
                    success["description"] = "按 seq 升序发送，Last-Event-ID 指定最后已收到的序号。"
                elif path.endswith("/files/{file_id}"):
                    success["headers"] = {"Content-Disposition": {"schema": {"type": "string"}}}
                    success["content"] = {
                        media: {"schema": {"type": "string", "format": "binary"}}
                        for media in (
                            "application/octet-stream",
                            "text/plain",
                            "text/markdown",
                            "image/jpeg",
                            "application/json",
                        )
                    }
                else:
                    if oid in requests:
                        op["requestBody"]["content"]["application/json"]["schema"] = requests[oid]
                    success["content"] = {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/" + responses[oid]}
                        }
                    }
                if name in ("write_draft", "read_draft"):
                    success["headers"] = {"ETag": {"schema": {"type": "string"}}}
                response["default"] = {
                    "description": "业务错误",
                    "content": {
                        "application/json": {"schema": {"$ref": "#/components/schemas/ApiError"}}
                    },
                }
        return result


def core_responses(schemas):
    """把主要写作路径的实际 JSON 字段映射到 OpenAPI，保留各任务额外字段。"""
    text = {"type": "string"}
    nullable = {"type": ["string", "null"]}
    number = {"type": "integer"}
    boolean = {"type": "boolean"}
    uid = {"type": "string", "format": "uuid"}
    optional_id = {"type": ["string", "null"], "format": "uuid"}
    obj = {"type": "object", "additionalProperties": True}

    def array(items):
        return {"type": "array", "items": items}

    def define(name, fields, optional=()):
        schemas[name] = {
            "type": "object",
            "properties": fields,
            "required": [k for k in fields if k not in optional],
        }
        return {"$ref": "#/components/schemas/" + name}

    def paged(name, item, **extra):
        define(name, {"items": array(item), "next_cursor": {"type": ["integer", "null"]}, **extra})

    for name in ("Draft", "ApiError"):
        schemas[name]["required"] = list(schemas[name]["properties"])
    stamp = {"id": uid, "lock_version": number}
    define("Csrf", {"csrf_token": text})
    define("LoginResult", {"id": uid, "csrf_token": text})
    define("Registration", {"id": uid, "verify_email": boolean, "recovery_code": text})
    define(
        "RegistrationOptions",
        {"registration_mode": text, "verify_email": boolean, "mail_reset": boolean},
    )
    define(
        "ConnectionCreated",
        {"id": uid, "model_profile_id": uid, "secret_configured": boolean},
    )
    define("DiscoveredModel", {"id": text, "name": text})
    define("ConnectionModels", {"items": array({"$ref": "#/components/schemas/DiscoveredModel"})})
    define("ModelProfileCreated", {"id": uid, "model_profile_id": uid, "existing": boolean})
    project = define(
        "Book",
        stamp
        | {
            "title": text,
            "main_branch_id": uid,
            "cover_id": optional_id,
            "synopsis": nullable,
            "genre": nullable,
            "status": text,
            "is_enabled": boolean,
            "project_id": uid,
        },
        ("project_id",),
    )
    define(
        "BookSettings",
        schemas["Book"]["properties"]
        | {
            "external_allowed": boolean,
            "language": text,
            "word_target": {"type": ["integer", "null"]},
            "writer_model_id": optional_id,
            "review_model_id": optional_id,
            "auto_trigger": {"$ref": "#/components/schemas/AutomaticPolicy"},
        },
        ("project_id",),
    )
    paged("Books", project)
    chapter = define(
        "ChapterInfo",
        stamp
        | {
            "title": text,
            "volume_id": optional_id,
            "sort_key": number,
            "chapter_kind": text,
            "display_number": nullable,
            "client_chapter_id": optional_id,
        },
        ("client_chapter_id",),
    )
    paged("Chapters", chapter, order_version=number)
    define(
        "Finalized",
        {
            "finalization_id": uid,
            "revision_id": uid,
            "etag": text,
            "extraction_task_id": optional_id,
            "extraction_error": text,
        },
        ("extraction_error",),
    )
    define(
        "FileResult",
        {
            "id": uid,
            "export_id": uid,
            "file_id": uid,
            "status": text,
            "scope": text,
            "manifest_id": uid,
            "contents": array(text),
        },
        ("id", "export_id", "manifest_id", "contents", "scope"),
    )
    boundary = define(
        "ImportBoundary", {"title": text, "start": number, "end": number, "heading": boolean}
    )
    define("ImportPreview", {"id": uid, "chapters": array(boundary), "mode": text, "file_id": uid})
    define("Imported", {"chapter_ids": array(uid), "operation_id": uid, "status": text})
    agent_version = define(
        "AgentVersionDetail",
        stamp
        | {
            "title": text,
            "definition": {"$ref": "#/components/schemas/AgentDefinition"},
            "definition_id": uid,
            "schema_version": number,
            "version": number,
            "project_id": optional_id,
        },
    )
    paged("AgentVersionList", agent_version)
    catalog_entry = define(
        "AgentCatalogEntry",
        stamp
        | {
            "definition_id": uid,
            "title": text,
            "project_id": optional_id,
            "version": number,
            "version_count": number,
            "updated_at": {"type": "string", "format": "date-time"},
            "state": text,
            "issues": array(text),
            "flow_count": number,
            "task_counts": {"type": "object", "additionalProperties": number},
        },
    )
    paged("AgentCatalog", catalog_entry)
    flow_ref = define(
        "AgentFlowRef",
        {
            "id": uid,
            "title": text,
            "version": number,
            "node": text,
            "agent_version": number,
            "input_names": array(text),
            "project_id": optional_id,
            "requires_binding": boolean,
        },
    )
    task_ref = define(
        "AgentTaskRef",
        {
            "id": uid,
            "status": text,
            "kind": text,
            "project_id": uid,
            "branch_id": uid,
            "chapter_id": optional_id,
            "flow_version_id": uid,
            "queue_reason": nullable,
            "updated_at": {"type": "string", "format": "date-time"},
            "agent_versions": array(number),
        },
    )
    define(
        "AgentDetail",
        {
            "versions": array(agent_version),
            "unavailable_versions": array(number),
            "state": text,
            "basis": text,
            "issues": array(text),
            "flows": array(flow_ref),
            "tasks": array(task_ref),
        },
    )
    define("AgentChange", {"definition_id": uid, "state": text})
    define(
        "AgentSimulation",
        {
            "prompt": text,
            "skills": array(text),
            "model_source": text,
            "model_label": text,
            "context_sources": array(text),
            "declared_tools": array(text),
        },
    )
    template = define(
        "RoleTemplate",
        {"key": text, "title": text, "type": text, "prompt": text, "context_sources": array(text)},
    )
    define("RoleTemplates", {"items": array(template)})
    define(
        "TeamReceipt",
        {"workflow_version_id": uid, "versions": {"type": "object", "additionalProperties": uid}},
    )
    node_model = define(
        "AgentModel",
        {
            "model_profile_id": uid,
            "model_name": text,
            "connection_id": uid,
            "connection_name": text,
            "endpoint_version": number,
        },
    )
    agent_node = define(
        "AgentNodePreview",
        {
            "id": text,
            "type": text,
            "models": array(node_model),
            "disabled": boolean,
            "fallback": {"anyOf": [node_model, {"type": "null"}]},
            "tools": array(text),
            "max_tool_rounds": number,
            "context_sources": array(text),
            "inputs": {"type": "object", "additionalProperties": text},
            "dependencies": array(text),
            "skill_ids": array(uid),
            "rounds": number,
            "agent_version_id": optional_id,
            "model_source": nullable,
            "agent_title": nullable,
            "agent_version": {"type": ["integer", "null"]},
            "declared_tools": array(text),
            "skill_labels": array(text),
        },
    )
    define(
        "ContextPreview",
        {
            "revision_id": uid,
            "model_name": text,
            "context_hash": text,
            "nodes": array(agent_node),
            "context": obj,
            "draft": text,
            "characters": number,
            "context_chars": number,
            "truncated": boolean,
            "omitted_passages": number,
            "reason": nullable,
        },
    )
    candidate = define(
        "ChapterCandidate",
        stamp
        | {
            "candidate_ref": text,
            "base_revision": uid,
            "status": text,
            "selection": {"type": ["array", "null"], "items": number, "minItems": 2, "maxItems": 2},
            "adoption": {"type": ["object", "null"]},
        },
    )
    task = stamp | {
        "task_id": uid,
        "chapter_id": optional_id,
        "status": text,
        "generation": number,
        "kind": text,
        "queue_reason": nullable,
        "updated_at": {"type": "string", "format": "date-time"},
        "last_seq": number,
        "allowed_actions": array(text),
        "flow_version_id": optional_id,
    }
    define("DiscussionReceipt", {"task_id": uid})
    define("DiscussionRemoval", {"removed_ids": array(uid)})
    paged(
        "ConversationPage",
        define(
            "ConversationSummary",
            {
                "id": uid,
                "lock_version": number,
                "question": text,
                "status": text,
                "title": text,
                "created_at": {"type": "string", "format": "date-time"},
            },
        ),
    )
    define("DiscussionStopped", {"status": text, "generation": number})
    define("PendingQuestions", {"questions": array(text), "queue_version": number})
    context = define(
        "DiscussionContext",
        {
            "covered": number,
            "summary": text,
            "before_chars": number,
            "after_chars": number,
            "limit": number,
            "context_hash": text,
        },
    )
    tool_use = define("DiscussionTool", {"tool": text, "turn": number, "matches": number})
    usage = define(
        "DiscussionUsage",
        {
            "model": text,
            "input_tokens": {"type": ["integer", "null"]},
            "output_tokens": {"type": ["integer", "null"]},
            "amount": nullable,
            "basis": text,
            "currency": nullable,
        },
    )
    direction = define("BookDirection", {"title": text, "body": text})
    follow_up = define(
        "DiscussionFollowUp",
        {
            "prompt": text | {"minLength": 1, "maxLength": 300},
            "options": array(text | {"minLength": 1, "maxLength": 120})
            | {"minItems": 2, "maxItems": 6, "uniqueItems": True},
        },
    )
    turn = define(
        "ConversationTurn",
        {
            "id": uid,
            "question": text,
            "reply": text,
            "directions": array(direction),
            "follow_up": follow_up,
        },
        optional=("follow_up",),
    )
    define(
        "Conversation",
        {
            "id": uid,
            "status": text,
            "question": text,
            "turns": array(turn),
            "generation": number,
            "last_seq": number,
            "partial": text,
            "interrupted": array(
                define("InterruptedTurn", {"id": uid, "question": text, "status": text})
            ),
            "reason": nullable,
            "tools": array(tool_use),
            "usage": array(usage),
            "context": {"anyOf": [context, {"type": "null"}]},
            "lookup": boolean,
            "questions": array(text),
            "queue_version": number,
            "model_profile_id": uid,
            "created_at": {"type": "string", "format": "date-time"},
            "draft": {"type": "object", "additionalProperties": text},
            "locked": array(text),
            "next_id": optional_id,
            "project_id": optional_id,
        },
    )
    define("TaskSnapshot", task)
    define(
        "TaskDetail",
        task
        | {
            "candidates": array(candidate),
            "debug_output": nullable,
            "outputs": obj,
            "resource_proposal": {"type": ["object", "null"]},
            "waiting": nullable,
        },
    )
    define("TaskReceipt", task | {"reused": number}, set(task) - {"task_id"} | {"reused"})
    define("OutlineBatch", {"task_id": uid, "selected": array(uid), "preserved": array(uid)})
    outline = define(
        "OutlineVersion", {"revision_no": number, "title": text, "body": text, "locked": boolean}
    )
    paged("OutlineHistory", outline)
    define("OutlineDiff", {"before": outline, "after": outline, "diff": text})
    define(
        "AnalysisCoverage",
        {
            "id": uid,
            "task_id": uid,
            "items": array(
                define("CoverageEntry", {"chapter_id": uid, "revision_id": uid, "status": text})
            ),
            "active": boolean,
            "reused": number,
        },
    )
    define("StudyStarted", task | {"run_id": uid})
    finding = define(
        "StudyObservation",
        stamp
        | {
            "claim": text,
            "kind": text,
            "dimension": text,
            "exercise": nullable,
            "evidence_ids": array(uid),
            "evidence_chapters": array(uid),
        },
    )
    define(
        "StudyResults",
        stamp
        | {
            "generation": number,
            "summary": text,
            "coverage": array(uid),
            "findings": array(finding),
            "completed_parts": number,
            "statistics": {
                "anyOf": [
                    {"type": "null"},
                    define(
                        "StudyStatistics",
                        {
                            "characters": number,
                            "sentences": number,
                            "paragraphs": number,
                            "mean_sentence_length": {"type": "number"},
                        },
                    ),
                ]
            },
            "partial": boolean,
            "gaps": array(
                define("StudyGap", {"chapter_key": uid, "part_no": number, "status": text})
            ),
        },
    )
    define(
        "StudyQuote",
        stamp
        | {
            "chapter_key": uid,
            "part_no": number,
            "paragraph_id": uid,
            "range_start": number,
            "range_end": number,
            "quote": text,
            "title": text,
            "text": text,
        },
    )
    define("RestoredLibrary", {"projects": array(uid), "notes": array(uid), "studies": array(uid)})
    return {
        "domains_" + key: value
        for key, value in {
            "accounts_csrf": "Csrf",
            "accounts_sign_in": "LoginResult",
            "accounts_register": "Registration",
            "accounts_options": "RegistrationOptions",
            "connections_create_connection": "ConnectionCreated",
            "connections_connection_models": "ConnectionModels",
            "connections_connection_models_preview": "ConnectionModels",
            "connections_add_profile": "ModelProfileCreated",
            "api_new_project": "Book",
            "discussions_discuss": "DiscussionReceipt",
            "discussions_preview_discussion": "DiscussionContext",
            "discussions_stop_discussion": "DiscussionStopped",
            "discussions_remove_discussion": "DiscussionRemoval",
            "discussions_queue_discussion": "PendingQuestions",
            "discussions_conversation": "Conversation",
            "discussions_recent": "ConversationPage",
            "discussions_confirm_book": "Book",
            "api_project": "BookSettings",
            "api_update_project": "BookSettings",
            "api_cancel_empty_import_project": "StatusResult",
            "api_restore_project": "Book",
            "api_enable_project": "Book",
            "api_projects": "Books",
            "api_new_chapter": "ChapterInfo",
            "api_chapters": "Chapters",
            "api_finalize": "Finalized",
            "files_export": "FileResult",
            "transfer_export_personal": "FileResult",
            "files_commit": "Imported",
            "files_preview_import": "ImportPreview",
            "tasks_context_preview": "ContextPreview",
            "tasks_task_detail": "TaskDetail",
            "tasks_create_task": "TaskReceipt",
            "memory_analyze": "TaskReceipt",
            "memory_analysis_coverage": "AnalysisCoverage",
            "planning_rolling": "OutlineBatch",
            "planning_outline_compare": "OutlineDiff",
            "planning_outline_versions": "OutlineHistory",
            "studies_start": "StudyStarted",
            "studies_report": "StudyResults",
            "studies_evidence": "StudyQuote",
            "transfer_restore": "RestoredLibrary",
        }.items()
    } | {
        "projectRestoreCommit": "RestoredLibrary",
        "new_agents": "AgentVersionDetail",
        "version_agents": "AgentVersionDetail",
        "list_agents": "AgentVersionList",
        "domains_agents_agent_catalog": "AgentCatalog",
        "domains_agents_simulate_agent": "AgentSimulation",
        "domains_agent_templates_install_team": "TeamReceipt",
        "domains_agent_templates_agent_templates": "RoleTemplates",
        "domains_agents_agent_detail": "AgentDetail",
        "domains_agents_agent_action": "AgentChange",
    }
