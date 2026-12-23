from django.core.management.base import BaseCommand, CommandError

from common.db import SYSTEM, active, actor, change
from domains import models as m


class Command(BaseCommand):
    help = "将已核对 UUID 的有效作者设为站点管理员"

    def add_arguments(self, parser):
        parser.add_argument("author_id")

    def handle(self, *args, **opts):
        with actor(SYSTEM):
            a = active(m.Account, id=opts["author_id"], account_kind="author").first()
            if not a:
                raise CommandError("作者不存在")
            change(a, is_staff=True)
