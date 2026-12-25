"""个人策划只将顶层 reply 的已解码前缀送给作者。"""

from time import monotonic

from pydantic_core import from_json

from common.db import SYSTEM, active, actor, require
from domains import models as m

from . import engine


def unfence(raw):
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw[3:].removeprefix("json").removesuffix("```").strip()
    return raw


class DiscussionStream:
    def __init__(self, node):
        self.node = node
        self.raw = bytearray()
        self.shown = ""
        self.dirty = False
        self.started = self.checked = self.renewed = monotonic()
        self.next_flush = 0

    def __call__(self, text):
        if text:
            self.raw.extend(text.encode())
            require(len(self.raw) <= 2_000_000, 502, "incomplete_response")
            self.dirty = True
        self.poll()

    def poll(self):
        now = monotonic()
        if now - self.started > 300 or (not self.raw and now - self.started > 90):
            # 服务商可能只发心跳。调用结果不明，禁止自动重试。
            raise TimeoutError
        if self.dirty and now >= self.next_flush:
            self.flush()
        if now - self.renewed >= 25:
            with actor(SYSTEM):
                task, _ = engine.current(self.node)
                engine.renew(self.node, task)
            self.renewed = self.checked = monotonic()
        elif now - self.checked >= 0.5:
            require(
                active(
                    m.Task, pk=self.node.task_id, status="running", generation=self.node.generation
                ).exists(),
                409,
                "stale_lease",
            )
            self.checked = monotonic()

    def flush(self):
        if not self.dirty:
            return
        self.dirty = False
        self.next_flush = monotonic() + 0.15
        try:
            value = from_json(unfence(self.raw.decode()).encode(), allow_partial="trailing-strings")
        except (ValueError, TypeError):
            return
        reply = value.get("reply") if isinstance(value, dict) else None
        if not isinstance(reply, str) or not reply.startswith(self.shown):
            return
        require(len(reply) <= 20000 and "\x00" not in reply, 502, "invalid_response")
        part = reply[len(self.shown) :]
        if not part:
            return
        with actor(SYSTEM):
            task, _ = engine.current(self.node)
            engine.event(task, "delta", {"text": part, "node_run_id": self.node.id})
        self.shown = reply
        self.checked = monotonic()
        self.next_flush = self.checked + 0.2
