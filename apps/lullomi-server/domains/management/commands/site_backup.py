from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from common.db import Problem
from domains.maintenance import backup, check_bundle, restore


class Command(BaseCommand):
    help = "整站备份、核验与空库恢复"
    requires_system_checks = ()

    def add_arguments(self, parser):
        action = parser.add_mutually_exclusive_group()
        action.add_argument("--verify", type=Path)
        action.add_argument("--restore", type=Path)

    def handle(self, *args, **opts):
        try:
            if opts["verify"]:
                return f"verified files={len(check_bundle(opts['verify'])['files'])}"
            if opts["restore"]:
                return f"restored files={restore(opts['restore'])}"
            bundle = backup()
            if not bundle:
                raise CommandError("backup_busy")
            return bundle
        except Problem as exc:
            raise CommandError(exc.code) from None
