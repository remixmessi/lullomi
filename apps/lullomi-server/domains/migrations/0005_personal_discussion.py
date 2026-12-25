from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("domains", "0004_agent_definition"),
    ]

    operations = [
        migrations.RunSQL(
            """ALTER TABLE lullomi.task DROP CONSTRAINT task_check2;
            COMMENT ON TABLE lullomi.task IS '作品、拆书与建书前个人对话任务的互斥归属';""",
            """ALTER TABLE lullomi.task ADD CONSTRAINT task_check2
            CHECK ((((scope = 'project'::text) AND (project_id IS NOT NULL) AND (branch_id IS NOT NULL) AND (study_id IS NULL) AND (kind <> 'study'::text))
            OR ((scope = 'study'::text) AND (project_id IS NULL) AND (branch_id IS NULL) AND (study_id IS NOT NULL) AND (kind = 'study'::text) AND (chapter_id IS NULL) AND (base_revision IS NULL) AND (flow_version_id IS NULL))));
            COMMENT ON TABLE lullomi.task IS '作品与拆书任务的互斥归属';""",
        ),
        migrations.AddConstraint(
            model_name="task",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("branch_id__isnull", False),
                        ("project_id__isnull", False),
                        ("scope", "project"),
                        ("study_id", None),
                        models.Q(("kind__in", ["study", "book_discussion"]), _negated=True),
                    ),
                    models.Q(
                        ("base_revision", None),
                        ("branch_id", None),
                        ("chapter_id", None),
                        ("flow_version_id", None),
                        ("kind", "study"),
                        ("project_id", None),
                        ("scope", "study"),
                        ("study_id__isnull", False),
                    ),
                    models.Q(
                        ("author_confirmed_at__isnull", False),
                        ("base_revision", None),
                        ("branch_id", None),
                        ("chapter_id", None),
                        ("flow_version_id", None),
                        ("kind", "book_discussion"),
                        ("project_id", None),
                        ("scope", "personal"),
                        ("study_id", None),
                    ),
                    _connector="OR",
                ),
                name="ck_task_scope",
            ),
        ),
    ]
