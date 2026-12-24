import logging
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections, connections

from domains.maintenance import backup, expire_files, purge, purge_agents, retry_backups
from worker.engine import claim, run_claimed, tick

logger = logging.getLogger(__name__)
WORKER_SLOTS = 8


def process(node):
    try:
        run_claimed(node)
    finally:
        connections.close_all()


def maintain():
    jobs = [("purge", purge), ("purge_agents", purge_agents), ("expire_files", expire_files)]
    if settings.BACKUPS:
        jobs.append(("retry_backups", retry_backups))
        jobs.append(("backup", lambda: backup(daily=True)))
    for name, run in jobs:
        try:
            run()
        except Exception as exc:  # noqa: BLE001 - 单项维护故障不阻断其他任务
            logger.error("maintenance %s failed: %s", name, type(exc).__name__)
        finally:
            connections.close_all()


def serve(stop):
    due = 0
    pending = set()
    maintenance = None
    # 先领取再分配线程，不让等待线程的任务消耗租约。维护另留一个线程。
    with ThreadPoolExecutor(max_workers=WORKER_SLOTS + 1) as pool:
        while not stop.is_set():
            close_old_connections()
            for future in list(pending):
                if future.done():
                    future.result()
                    pending.remove(future)
            if time.monotonic() >= due and (not maintenance or maintenance.done()):
                due = time.monotonic() + 30
                maintenance = pool.submit(maintain)
            if not stop.is_set():
                # 本地满载也要更新队首原因，但不能提前占用下一项租约。
                node = claim(can_start=len(pending) < WORKER_SLOTS)
                if node:
                    pending.add(pool.submit(process, node))
                    continue
            stop.wait(0.5)
    for future in pending:
        future.result()


class Command(BaseCommand):
    help = "执行数据库队列中的任务"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **opts):
        if opts["once"]:
            tick()
            return
        stop = Event()
        old = {
            sig: signal.signal(sig, lambda *_: stop.set())
            for sig in (signal.SIGTERM, signal.SIGINT)
        }
        try:
            serve(stop)
        finally:
            for sig, handler in old.items():
                signal.signal(sig, handler)
