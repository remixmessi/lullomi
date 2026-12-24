import uuid
from pathlib import Path

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("domains", "0003_review_controls"),
    ]

    state = [
        migrations.CreateModel(
            name="AgentDefinition",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(editable=False)),
                ("updated_at", models.DateTimeField(editable=False)),
                ("created_by", models.UUIDField(editable=False)),
                ("updated_by", models.UUIDField(editable=False)),
                ("is_enabled", models.BooleanField(default=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("deleted_at", models.DateTimeField(editable=False, null=True)),
                ("deleted_by", models.UUIDField(editable=False, null=True)),
                ("lock_version", models.BigIntegerField(default=1, editable=False)),
                ("owner_id", models.UUIDField()),
                ("project_id", models.UUIDField(null=True)),
                ("title", models.TextField()),
                ("schema_version", models.IntegerField()),
                ("definition", models.JSONField()),
                ("version", models.IntegerField()),
                ("current_version_id", models.UUIDField()),
                ("is_archived", models.BooleanField(default=False)),
                ("access_version", models.BigIntegerField(default=1, editable=False)),
            ],
            options={
                "db_table": "agent_definition",
                "indexes": [
                    models.Index(fields=["owner_id", "-updated_at", "id"], name="ix_agent_catalog")
                ],
                "constraints": [
                    models.UniqueConstraint(fields=("owner_id", "id"), name="uq_agent_owner_id"),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("access_version__gt", 0), ("schema_version__gt", 0), ("version__gt", 0)
                        ),
                        name="ck_agent_versions",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("is_archived", False),
                            models.Q(("is_deleted", False), ("is_enabled", False)),
                            _connector="OR",
                        ),
                        name="ck_agent_archive",
                    ),
                ],
            },
        ),
    ]
    forward, reverse = (
        Path(__file__)
        .with_name("agent_definition_v4.sql")
        .read_text(encoding="utf-8")
        .split("-- 反向迁移")
    )
    operations = [migrations.RunSQL(forward, reverse, state_operations=state)]
