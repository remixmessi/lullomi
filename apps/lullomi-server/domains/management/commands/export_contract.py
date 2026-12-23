import json
from pathlib import Path

from django.core.management.base import BaseCommand

from common.web import api


class Command(BaseCommand):
    help = "导出版本化 OpenAPI JSON"

    def add_arguments(self, parser):
        parser.add_argument("path", type=Path)

    def handle(self, *args, **opts):
        spec = api.get_openapi_schema()
        opts["path"].write_text(
            json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )
        return f"{len(spec['paths'])} paths, {sum(map(len, spec['paths'].values()))} operations"
