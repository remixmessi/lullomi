"""ORM mappings for the PostgreSQL schema owned by Django migrations."""

from typing import ClassVar
from uuid import uuid4

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    created_at = models.DateTimeField(editable=False)
    updated_at = models.DateTimeField(editable=False)
    created_by = models.UUIDField(editable=False)
    updated_by = models.UUIDField(editable=False)
    is_enabled = models.BooleanField(default=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, editable=False)
    deleted_by = models.UUIDField(null=True, editable=False)
    lock_version = models.BigIntegerField(default=1, editable=False)

    class Meta:
        abstract = True


class Account(AbstractBaseUser, Record):
    USERNAME_FIELD = "username"
    objects = BaseUserManager()

    @property
    def is_active(self):
        return self.account_kind == "author" and self.is_enabled and not self.is_deleted

    username = models.TextField(unique=True)
    display_name = models.TextField()
    email = models.TextField(null=True)
    email_verified_at = models.DateTimeField(null=True)
    password = models.TextField(null=True)
    account_kind = models.TextField(default="author")
    is_staff = models.BooleanField(default=False)
    is_superuser = models.BooleanField(default=False)
    last_login = models.DateTimeField(null=True)

    class Meta:
        db_table = "account"


class SitePolicy(Record):
    singleton = models.BooleanField(default=True)
    site_name = models.TextField()
    registration_mode = models.TextField()
    verify_email = models.BooleanField(default=False)
    mail_reset = models.BooleanField(default=False)
    smtp_ref = models.TextField(null=True)
    resource_profile = models.TextField()
    upload_bytes = models.BigIntegerField()
    storage_bytes = models.BigIntegerField()
    worker_limit = models.IntegerField()
    retention = models.JSONField()

    class Meta:
        db_table = "site_policy"


class ModulePermission(Record):
    owner_id = models.UUIDField()
    module_key = models.TextField()
    allowed = models.BooleanField()

    class Meta:
        db_table = "module_permission"


class Invite(Record):
    issuer_id = models.UUIDField()
    token_digest = models.TextField()
    expires_at = models.DateTimeField()
    redeemed_at = models.DateTimeField(null=True)
    redeemed_by = models.UUIDField(null=True)
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "invite"


class AccountRecovery(Record):
    owner_id = models.UUIDField()
    kind = models.TextField()
    token_digest = models.TextField()
    expires_at = models.DateTimeField(null=True)
    used_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)
    target_email = models.TextField(null=True)

    class Meta:
        db_table = "account_recovery"


class DeviceSession(Record):
    owner_id = models.UUIDField()
    session_ref = models.TextField()
    device_label = models.TextField()
    trusted = models.BooleanField(default=False)
    last_seen = models.DateTimeField()
    last_sync = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "device_session"


class AuthorPreference(Record):
    owner_id = models.UUIDField()
    feature = models.TextField()
    feature_enabled = models.BooleanField(null=True)
    value_json = models.JSONField()

    class Meta:
        db_table = "author_preference"


class DeletionRequest(Record):
    owner_id = models.UUIDField()
    impact_version = models.BigIntegerField()
    impact = models.JSONField()
    requested_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)
    purged_at = models.DateTimeField(null=True)
    status = models.TextField()

    class Meta:
        db_table = "deletion_request"


class AuditEvent(Record):
    actor_id = models.UUIDField(null=True)
    action = models.TextField()
    target_kind = models.TextField()
    target_id = models.UUIDField(null=True)
    outcome = models.TextField()
    request_id = models.UUIDField()
    occurred_at = models.DateTimeField()

    class Meta:
        db_table = "audit_event"


class FileObject(Record):
    owner_id = models.UUIDField()
    storage_key = models.TextField()
    checksum = models.TextField()
    media_type = models.TextField()
    size_bytes = models.BigIntegerField()
    status = models.TextField()
    expires_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "file_object"


class Project(Record):
    owner_id = models.UUIDField()
    title = models.TextField()
    main_branch_id = models.UUIDField()
    synopsis = models.TextField(null=True)
    genre = models.TextField(null=True)
    cover_id = models.UUIDField(null=True)
    status = models.TextField()

    class Meta:
        db_table = "project"


class Branch(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    name = models.TextField()
    parent_id = models.UUIDField(null=True)
    fork_revision_id = models.UUIDField(null=True)
    order_version = models.BigIntegerField(default=1)

    class Meta:
        db_table = "branch"


class ProjectOverride(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    feature = models.TextField()
    mode = models.TextField()
    value_json = models.JSONField(null=True)

    class Meta:
        db_table = "project_override"


class Volume(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    title = models.TextField()
    sort_key = models.BigIntegerField()

    class Meta:
        db_table = "volume"


class Chapter(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    volume_id = models.UUIDField(null=True)
    title = models.TextField()
    sort_key = models.BigIntegerField()
    chapter_kind = models.TextField(default="body")
    display_number = models.TextField(null=True)

    class Meta:
        db_table = "chapter"


class Revision(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    seq = models.BigIntegerField()
    parent_id = models.UUIDField(null=True)
    content_json = models.JSONField()
    plain_text = models.TextField()
    schema_version = models.IntegerField()
    checksum = models.TextField()
    origin = models.TextField()
    word_count = models.IntegerField()

    class Meta:
        db_table = "revision"


class ChapterHead(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    draft_id = models.UUIDField()
    final_id = models.UUIDField(null=True)

    class Meta:
        db_table = "chapter_head"


class Finalization(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    approved_by = models.UUIDField()
    confirmed_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True)
    replaced_at = models.DateTimeField(null=True)
    operation_id = models.UUIDField()

    class Meta:
        db_table = "finalization"


class ParagraphMap(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    old_revision = models.UUIDField()
    old_paragraph = models.UUIDField()
    new_revision = models.UUIDField()
    new_paragraph = models.UUIDField()

    class Meta:
        db_table = "paragraph_map"


class Annotation(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    paragraph_id = models.UUIDField()
    range_start = models.IntegerField()
    range_end = models.IntegerField()
    kind = models.TextField()
    body = models.TextField(null=True)
    current_revision_id = models.UUIDField(null=True)
    current_anchor = models.JSONField(null=True)
    status = models.TextField()

    class Meta:
        db_table = "annotation"


class ProtectedRange(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    paragraph_id = models.UUIDField()
    range_start = models.IntegerField()
    range_end = models.IntegerField()
    reason = models.TextField(null=True)

    class Meta:
        db_table = "protected_range"


class WorkspaceState(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    device_id = models.UUIDField()
    layout_key = models.TextField()
    state_json = models.JSONField()

    class Meta:
        db_table = "workspace_state"


class OfflineChapter(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    client_chapter_id = models.UUIDField()
    chapter_id = models.UUIDField()
    operation_id = models.UUIDField()

    class Meta:
        db_table = "offline_chapter"


class Snapshot(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    reason = models.TextField()
    order_version = models.BigIntegerField()
    manifest_hash = models.TextField()

    class Meta:
        db_table = "snapshot"


class SnapshotItem(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    snapshot_id = models.UUIDField()
    object_kind = models.TextField()
    object_id = models.UUIDField()
    revision_id = models.UUIDField(null=True)
    frozen_data = models.JSONField(null=True)

    class Meta:
        db_table = "snapshot_item"


class ChapterOperation(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    kind = models.TextField()
    before_snapshot_id = models.UUIDField()
    after_snapshot_id = models.UUIDField()
    affected_ids = models.JSONField()
    inverse_of = models.UUIDField(null=True)
    actor_id = models.UUIDField()

    class Meta:
        db_table = "chapter_operation"


class ImportJob(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    file_id = models.UUIDField()
    manifest_hash = models.TextField()
    mode = models.TextField()
    mapping = models.JSONField()
    order_version = models.BigIntegerField()
    status = models.TextField()

    class Meta:
        db_table = "import_job"


class ChapterHandoff(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    status = models.TextField()
    summary = models.TextField(null=True)
    pending_items = models.JSONField()
    source_refs = models.JSONField()
    author_notes = models.TextField(null=True)
    approved_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "chapter_handoff"


class World(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    name = models.TextField()
    description = models.TextField(null=True)
    rules = models.JSONField()

    class Meta:
        db_table = "world"


class EntityType(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    world_id = models.UUIDField()
    definition_id = models.UUIDField()
    version = models.IntegerField()
    name = models.TextField()
    schema_json = models.JSONField()

    class Meta:
        db_table = "entity_type"


class Entity(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    world_id = models.UUIDField()
    type_id = models.UUIDField()
    name = models.TextField()
    normalized = models.TextField()
    attributes = models.JSONField()
    locked = models.BooleanField(default=False)

    class Meta:
        db_table = "entity"


class Alias(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    entity_id = models.UUIDField()
    alias = models.TextField()
    normalized = models.TextField()

    class Meta:
        db_table = "alias"


class BranchClock(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    story_time = models.BigIntegerField(null=True)
    disclosure_order = models.BigIntegerField()

    class Meta:
        db_table = "branch_clock"


class OutlineNode(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    parent_id = models.UUIDField(null=True)
    chapter_id = models.UUIDField(null=True)
    title = models.TextField()
    kind = models.TextField()
    position = models.BigIntegerField()
    body = models.TextField()
    locked = models.BooleanField(default=False)
    revision_no = models.IntegerField(default=1)
    status = models.TextField()

    class Meta:
        db_table = "outline_node"


class PlanningItem(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    mode = models.TextField()
    outline_id = models.UUIDField(null=True)
    proposal = models.JSONField()
    status = models.TextField()
    locked = models.BooleanField(default=False)

    class Meta:
        db_table = "planning_item"


class Plotline(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    title = models.TextField()
    summary = models.TextField(null=True)
    status = models.TextField()

    class Meta:
        db_table = "plotline"


class PlotlineLink(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    plotline_id = models.UUIDField()
    outline_id = models.UUIDField()

    class Meta:
        db_table = "plotline_link"


class Foreshadow(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    title = models.TextField()
    status = models.TextField()
    planned_chapter_id = models.UUIDField(null=True)
    note = models.TextField(null=True)

    class Meta:
        db_table = "foreshadow"


class ForeshadowEvent(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    foreshadow_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    action = models.TextField()
    note = models.TextField(null=True)

    class Meta:
        db_table = "foreshadow_event"


class StoryEvent(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    title = models.TextField()
    story_time = models.BigIntegerField(null=True)
    status = models.TextField()

    class Meta:
        db_table = "story_event"


class MemoryPolicy(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    fact_kind = models.TextField()
    mode = models.TextField()
    version = models.IntegerField()

    class Meta:
        db_table = "memory_policy"


class Fact(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    kind = models.TextField()
    body = models.TextField()
    status = models.TextField()
    importance = models.TextField()
    policy_version = models.IntegerField()
    origin = models.TextField()

    class Meta:
        db_table = "fact"


class FactSource(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    fact_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    paragraph_id = models.UUIDField()
    quote = models.TextField()
    checksum = models.TextField()

    class Meta:
        db_table = "fact_source"


class MemoryDecision(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    fact_id = models.UUIDField()
    actor_id = models.UUIDField()
    before_state = models.TextField()
    after_state = models.TextField()
    reason = models.TextField(null=True)

    class Meta:
        db_table = "memory_decision"


class Knowledge(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    character_id = models.UUIDField()
    fact_id = models.UUIDField()
    learned_at = models.UUIDField()
    belief = models.TextField()

    class Meta:
        db_table = "knowledge"


class EntityState(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    entity_id = models.UUIDField()
    state_json = models.JSONField()
    event_id = models.UUIDField()
    source_id = models.UUIDField()
    valid_from = models.BigIntegerField()
    valid_to = models.BigIntegerField(null=True)

    class Meta:
        db_table = "entity_state"


class Relation(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    subject_id = models.UUIDField()
    predicate = models.TextField()
    object_id = models.UUIDField()
    event_id = models.UUIDField()
    source_id = models.UUIDField()
    valid_from = models.BigIntegerField()
    valid_to = models.BigIntegerField(null=True)

    class Meta:
        db_table = "relation"


class DerivedRecord(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    kind = models.TextField()
    revision_id = models.UUIDField()
    payload = models.JSONField()
    status = models.TextField()
    order_version = models.BigIntegerField()

    class Meta:
        db_table = "derived_record"


class Dependency(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    source_version = models.UUIDField()
    derived_id = models.UUIDField()

    class Meta:
        db_table = "dependency"


class Invalidation(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    invalid_version = models.UUIDField()
    invalidated_at = models.DateTimeField()
    reason = models.TextField()

    class Meta:
        db_table = "invalidation"


class Asset(Record):
    owner_id = models.UUIDField()
    title = models.TextField()
    kind = models.TextField()
    file_id = models.UUIDField(null=True)
    body = models.TextField(null=True)
    checksum = models.TextField()
    tags = models.JSONField()
    source_label = models.TextField(null=True)

    class Meta:
        db_table = "asset"


class ResourceGrant(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    asset_id = models.UUIDField()
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "resource_grant"


class ResourceReference(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    revision_id = models.UUIDField()
    grant_id = models.UUIDField()
    paragraph_id = models.UUIDField()

    class Meta:
        db_table = "resource_reference"


class StyleProfile(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    definition_id = models.UUIDField()
    scene = models.TextField()
    version = models.IntegerField()
    method_text = models.TextField()
    sample_refs = models.JSONField()
    approval = models.TextField()
    approved_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "style_profile"


class DataPolicy(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    external_allowed = models.BooleanField(default=False)
    policy_version = models.IntegerField(default=1)

    class Meta:
        db_table = "data_policy"


class ApprovedEndpoint(Record):
    endpoint = models.TextField()
    private_network = models.BooleanField()
    approved_at = models.DateTimeField()
    approved_by = models.UUIDField()

    class Meta:
        db_table = "approved_endpoint"


class ModelConnection(Record):
    owner_id = models.UUIDField()
    name = models.TextField()
    endpoint = models.TextField()
    protocol = models.TextField()
    secret_ref = models.TextField(null=True)
    endpoint_version = models.BigIntegerField(default=1)
    authorized_version = models.BigIntegerField(null=True)
    tested_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "model_connection"


class ModelProfile(Record):
    owner_id = models.UUIDField()
    connection_id = models.UUIDField()
    model_name = models.TextField()
    abilities = models.JSONField()
    params = models.JSONField()
    input_price = models.DecimalField(null=True, max_digits=24, decimal_places=10)
    output_price = models.DecimalField(null=True, max_digits=24, decimal_places=10)
    currency = models.TextField(null=True)

    class Meta:
        db_table = "model_profile"


class ModelGrant(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    model_profile_id = models.UUIDField()
    endpoint_version = models.BigIntegerField()
    purpose = models.TextField()
    allow_fallback = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "model_grant"


class SkillVersion(Record):
    owner_id = models.UUIDField()
    definition_id = models.UUIDField()
    version = models.IntegerField()
    title = models.TextField()
    schema_version = models.IntegerField()
    definition = models.JSONField()
    project_id = models.UUIDField(null=True)

    class Meta:
        db_table = "skill_version"


class AgentDefinition(Record):
    """作者维护的当前智能体。version 是业务版本，access_version 只在撤权时递增。"""

    owner_id = models.UUIDField()
    project_id = models.UUIDField(null=True)
    title = models.TextField()
    schema_version = models.IntegerField()
    definition = models.JSONField()
    version = models.IntegerField()
    current_version_id = models.UUIDField()
    is_archived = models.BooleanField(default=False)
    access_version = models.BigIntegerField(default=1, editable=False)

    class Meta:
        db_table = "agent_definition"
        constraints = [  # noqa: RUF012
            models.UniqueConstraint(fields=["owner_id", "id"], name="uq_agent_owner_id"),
            models.CheckConstraint(
                condition=models.Q(version__gt=0, schema_version__gt=0, access_version__gt=0),
                name="ck_agent_versions",
            ),
            models.CheckConstraint(
                condition=models.Q(is_archived=False)
                | models.Q(is_enabled=False, is_deleted=False),
                name="ck_agent_archive",
            ),
        ]
        indexes = [models.Index(fields=["owner_id", "-updated_at", "id"], name="ix_agent_catalog")]  # noqa: RUF012


class AgentVersion(Record):
    owner_id = models.UUIDField()
    definition_id = models.UUIDField()
    version = models.IntegerField()
    title = models.TextField()
    schema_version = models.IntegerField()
    definition = models.JSONField()
    project_id = models.UUIDField(null=True)

    class Meta:
        db_table = "agent_version"


class FlowVersion(Record):
    owner_id = models.UUIDField()
    definition_id = models.UUIDField()
    version = models.IntegerField()
    title = models.TextField()
    schema_version = models.IntegerField()
    definition = models.JSONField()
    project_id = models.UUIDField(null=True)

    class Meta:
        db_table = "flow_version"


class FlowBinding(Record):
    owner_id = models.UUIDField()
    flow_version_id = models.UUIDField()
    node_id = models.TextField()
    agent_version_id = models.UUIDField(null=True)
    model_profile_id = models.UUIDField(null=True)

    class Meta:
        db_table = "flow_binding"


class SkillGrant(Record):
    owner_id = models.UUIDField()
    agent_version_id = models.UUIDField()
    skill_version_id = models.UUIDField()
    scope = models.TextField()

    class Meta:
        db_table = "skill_grant"


class Submission(Record):
    owner_id = models.UUIDField()
    kind = models.TextField()
    source_version = models.UUIDField()
    title = models.TextField()
    sanitized_package = models.JSONField()
    status = models.TextField()
    reviewed_by = models.UUIDField(null=True)
    reviewed_at = models.DateTimeField(null=True)
    note = models.TextField(null=True)

    class Meta:
        db_table = "submission"


class PublicResource(Record):
    submission_id = models.UUIDField()
    title = models.TextField()
    kind = models.TextField()
    version = models.IntegerField()
    package = models.JSONField()

    class Meta:
        db_table = "public_resource"


class Task(Record):
    owner_id = models.UUIDField()
    scope = models.TextField()
    project_id = models.UUIDField(null=True)
    branch_id = models.UUIDField(null=True)
    study_id = models.UUIDField(null=True)
    kind = models.TextField()
    chapter_id = models.UUIDField(null=True)
    base_revision = models.UUIDField(null=True)
    author_confirmed_at = models.DateTimeField(null=True)
    flow_version_id = models.UUIDField(null=True)
    idempotency_key = models.TextField()
    request_hash = models.TextField()
    status = models.TextField()
    generation = models.IntegerField(default=1)
    input_refs = models.JSONField()
    queue_reason = models.TextField(null=True)
    available_at = models.DateTimeField()

    class Meta:
        db_table = "task"
        constraints: ClassVar = [
            models.CheckConstraint(
                name="ck_task_scope",
                condition=(
                    models.Q(
                        scope="project",
                        project_id__isnull=False,
                        branch_id__isnull=False,
                        study_id=None,
                    )
                    & ~models.Q(kind__in=["study", "book_discussion"])
                    | models.Q(
                        scope="study",
                        kind="study",
                        study_id__isnull=False,
                        project_id=None,
                        branch_id=None,
                        chapter_id=None,
                        base_revision=None,
                        flow_version_id=None,
                    )
                    | models.Q(
                        scope="personal",
                        kind="book_discussion",
                        project_id=None,
                        branch_id=None,
                        study_id=None,
                        chapter_id=None,
                        base_revision=None,
                        flow_version_id=None,
                        author_confirmed_at__isnull=False,
                    )
                ),
            ),
        ]


class NodeRun(Record):
    owner_id = models.UUIDField()
    task_id = models.UUIDField()
    generation = models.IntegerField()
    node_path = models.TextField()
    round_no = models.IntegerField()
    attempt = models.IntegerField()
    status = models.TextField()
    lease_until = models.DateTimeField(null=True)
    lease_owner = models.TextField(null=True)
    output_ref = models.TextField(null=True)

    class Meta:
        db_table = "node_run"


class TaskEvent(Record):
    owner_id = models.UUIDField()
    task_id = models.UUIDField()
    seq = models.BigIntegerField()
    generation = models.IntegerField()
    kind = models.TextField()
    payload_ref = models.TextField(null=True)

    class Meta:
        db_table = "task_event"
        indexes: ClassVar = [
            models.Index(
                fields=["owner_id", "-created_at"],
                condition=models.Q(kind="started", is_enabled=True, is_deleted=False),
                name="ix_task_event_owner_started",
            )
        ]


class Notification(Record):
    owner_id = models.UUIDField()
    task_id = models.UUIDField()
    event_seq = models.BigIntegerField()
    read_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "notification"


class Outbox(Record):
    owner_id = models.UUIDField()
    task_id = models.UUIDField()
    kind = models.TextField()
    event_key = models.TextField()
    deliver_after = models.DateTimeField()
    processed_at = models.DateTimeField(null=True)
    attempt = models.IntegerField(default=0)

    class Meta:
        db_table = "outbox"


class IdempotencyRecord(Record):
    owner_id = models.UUIDField()
    action = models.TextField()
    request_key = models.TextField()
    request_hash = models.TextField()
    result_ref = models.TextField()
    expires_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "idempotency_record"


class ModelCall(Record):
    owner_id = models.UUIDField()
    node_run_id = models.UUIDField()
    call_id = models.UUIDField()
    model_profile_id = models.UUIDField()
    model_name = models.TextField()
    provider_ref = models.TextField(null=True)
    input_tokens = models.BigIntegerField(null=True)
    output_tokens = models.BigIntegerField(null=True)
    amount = models.DecimalField(null=True, max_digits=24, decimal_places=10)
    currency = models.TextField(null=True)
    basis = models.TextField(default="unknown")
    status = models.TextField()

    class Meta:
        db_table = "model_call"


class AnalysisItem(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    task_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    config_hash = models.TextField()
    status = models.TextField()
    result_ref = models.TextField(null=True)

    class Meta:
        db_table = "analysis_item"


class Suggestion(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    task_id = models.UUIDField()
    node_run_id = models.UUIDField()
    chapter_id = models.UUIDField()
    base_revision = models.UUIDField()
    range_ref = models.JSONField()
    candidate_ref = models.TextField()
    status = models.TextField()

    class Meta:
        db_table = "suggestion"


class ReviewIssue(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    task_id = models.UUIDField()
    node_run_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    kind = models.TextField()
    evidence_refs = models.JSONField()
    severity = models.TextField()
    disposition = models.TextField()
    reason = models.TextField(null=True)

    class Meta:
        db_table = "review_issue"


class QuestionScope(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    task_id = models.UUIDField()
    through_chapter_id = models.UUIDField()
    order_version = models.BigIntegerField()
    viewpoint_id = models.UUIDField(null=True)
    source_manifest = models.JSONField()
    question = models.TextField()
    answer = models.TextField(null=True)
    status = models.TextField()

    class Meta:
        db_table = "question_scope"


class AnswerEvidence(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    question_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    paragraph_id = models.UUIDField()
    range_start = models.IntegerField()
    range_end = models.IntegerField()
    quote = models.TextField()

    class Meta:
        db_table = "answer_evidence"


class Study(Record):
    owner_id = models.UUIDField()
    title = models.TextField()
    status = models.TextField()

    class Meta:
        db_table = "study"


class StudyVersion(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version = models.IntegerField()
    file_id = models.UUIDField(null=True)
    manifest_hash = models.TextField()
    source_status = models.TextField()

    class Meta:
        db_table = "study_version"


class StudyChapter(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    chapter_key = models.UUIDField()
    ordinal = models.IntegerField()
    title = models.TextField()
    text_ref = models.TextField(null=True)
    checksum = models.TextField()

    class Meta:
        db_table = "study_chapter"


class StudyDimension(Record):
    owner_id = models.UUIDField()
    definition_id = models.UUIDField()
    version = models.IntegerField()
    name = models.TextField()
    question = models.TextField()
    output_schema = models.JSONField()
    example = models.TextField(null=True)

    class Meta:
        db_table = "study_dimension"


class StudyTemplate(Record):
    owner_id = models.UUIDField()
    definition_id = models.UUIDField()
    title = models.TextField()
    version = models.IntegerField()

    class Meta:
        db_table = "study_template"


class StudyTemplateItem(Record):
    owner_id = models.UUIDField()
    template_version_id = models.UUIDField()
    dimension_version_id = models.UUIDField()
    position = models.IntegerField()

    class Meta:
        db_table = "study_template_item"


class StudyRun(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    task_id = models.UUIDField()
    scope = models.TextField()
    template_version_id = models.UUIDField(null=True)
    dimensions = models.JSONField()
    config_hash = models.TextField()

    class Meta:
        db_table = "study_run"


class StudySelection(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    run_id = models.UUIDField()
    chapter_key = models.UUIDField()

    class Meta:
        db_table = "study_selection"


class StudyItem(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    run_id = models.UUIDField()
    chapter_key = models.UUIDField()
    part_no = models.IntegerField()
    status = models.TextField()
    result_ref = models.TextField(null=True)

    class Meta:
        db_table = "study_item"


class StudyReport(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    run_id = models.UUIDField()
    generation = models.IntegerField()
    coverage = models.JSONField()
    summary = models.TextField()

    class Meta:
        db_table = "study_report"


class StudyFinding(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    run_id = models.UUIDField()
    report_id = models.UUIDField()
    dimension = models.TextField()
    claim = models.TextField()
    kind = models.TextField()
    exercise = models.TextField(null=True)

    class Meta:
        db_table = "study_finding"


class StudyEvidence(Record):
    owner_id = models.UUIDField()
    study_id = models.UUIDField()
    version_id = models.UUIDField()
    run_id = models.UUIDField()
    finding_id = models.UUIDField()
    chapter_key = models.UUIDField()
    part_no = models.IntegerField()
    item_status = models.TextField(default="completed")
    paragraph_id = models.UUIDField()
    range_start = models.IntegerField()
    range_end = models.IntegerField()
    quote = models.TextField()
    checksum = models.TextField()

    class Meta:
        db_table = "study_evidence"


class StyleProposal(Record):
    owner_id = models.UUIDField()
    method_text = models.TextField()
    source_run_id = models.UUIDField(null=True)
    status = models.TextField()
    style_profile_id = models.UUIDField(null=True)
    project_id = models.UUIDField(null=True)
    approved_version = models.IntegerField(null=True)

    class Meta:
        db_table = "style_proposal"


class WritingGoal(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    period = models.TextField()
    metric = models.TextField()
    target = models.BigIntegerField(null=True)

    class Meta:
        db_table = "writing_goal"


class WritingDelta(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    operation_id = models.UUIDField()
    manual_added = models.IntegerField()
    ai_accepted = models.IntegerField()
    removed = models.IntegerField()
    origin = models.TextField()
    recorded_at = models.DateTimeField()

    class Meta:
        db_table = "writing_delta"


class ReleaseSlot(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    queue_version = models.BigIntegerField()
    position = models.IntegerField()
    chapter_id = models.UUIDField(null=True)
    kind = models.TextField()

    class Meta:
        db_table = "release_slot"


class ReleaseRecord(Record):
    owner_id = models.UUIDField()
    project_id = models.UUIDField()
    branch_id = models.UUIDField()
    chapter_id = models.UUIDField()
    revision_id = models.UUIDField()
    channel = models.TextField()
    published_at = models.DateTimeField()
    marked_at = models.DateTimeField()
    queue_version = models.BigIntegerField()
    position = models.IntegerField()
    note = models.TextField(null=True)

    class Meta:
        db_table = "release_record"


class BackupManifest(Record):
    owner_id = models.UUIDField()
    scope = models.TextField()
    project_id = models.UUIDField(null=True)
    schema_version = models.IntegerField()
    storage_key = models.TextField()
    checksum = models.TextField()
    verified_at = models.DateTimeField(null=True)
    entries = models.JSONField()
    base_id = models.UUIDField(null=True)

    class Meta:
        db_table = "backup_manifest"


class ExportJob(Record):
    owner_id = models.UUIDField()
    scope = models.TextField()
    manifest_id = models.UUIDField(null=True)
    file_id = models.UUIDField(null=True)
    include_study_source = models.BooleanField(default=False)
    status = models.TextField()
    expires_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "export_job"


class RestoreJob(Record):
    owner_id = models.UUIDField()
    manifest_id = models.UUIDField()
    mode = models.TextField()
    status = models.TextField()
    request_key = models.TextField()
    restore_mapping = models.JSONField()
    completed_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "restore_job"


class TransferItem(Record):
    owner_id = models.UUIDField()
    restore_id = models.UUIDField()
    manifest_id = models.UUIDField()
    item_type = models.TextField()
    source_id = models.UUIDField()
    target_id = models.UUIDField(null=True)
    state = models.TextField()

    class Meta:
        db_table = "transfer_item"


class RateLimitBucket(Record):
    key = models.TextField(unique=True)
    window_start = models.DateTimeField()
    attempts = models.IntegerField()

    class Meta:
        db_table = "rate_limit_bucket"
        indexes: ClassVar = [
            models.Index(fields=["window_start"], name="rate_limit_bucket_window_idx")
        ]
        constraints: ClassVar = [
            models.CheckConstraint(
                condition=models.Q(attempts__gt=0), name="rate_limit_bucket_attempts_check"
            )
        ]
