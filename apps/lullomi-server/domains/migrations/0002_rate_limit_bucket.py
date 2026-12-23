from django.db import migrations

SQL = """
CREATE TABLE lullomi.rate_limit_bucket (
    key text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    attempts integer NOT NULL CHECK (attempts > 0)
);
CREATE INDEX rate_limit_bucket_window_idx ON lullomi.rate_limit_bucket (window_start);
"""
REVERSE = "DROP TABLE lullomi.rate_limit_bucket;"


class Migration(migrations.Migration):
    dependencies = [("domains", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
