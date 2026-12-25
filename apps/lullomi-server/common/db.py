import hashlib
import json
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from uuid import UUID

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from domains import models as m

SYSTEM = UUID("00000000-0000-4000-8000-000000000001")


class Problem(Exception):
    def __init__(self, status=422, code="invalid_input", message="请检查输入"):
        self.status, self.code, self.message = status, code, message
        super().__init__(code)


def require(ok, status=422, code="invalid_input", message="请检查输入"):
    if not ok:
        raise Problem(status, code, message)


def ensure(found):
    require(found is not None, 404, "not_found", "未找到可访问的资源")
    return found


def active(model, **kw):
    return model.objects.filter(is_enabled=True, is_deleted=False, **kw)


def one(model, **kw):
    return ensure(active(model, **kw).first())


_files = ContextVar("pending_files", default=None)


def track_file(path):
    pending = _files.get()
    require(pending is not None, 500, "transaction_required")
    pending.callback(path.unlink, missing_ok=True)


@contextmanager
def actor(identity):
    # 嵌套事务成功后把清理职责移交给父事务，提交失败时删除已写入的新文件。
    parent = _files.get()
    with ExitStack() as pending:
        token = _files.set(pending)
        try:
            with _actor(identity):
                if parent is None:
                    transaction.on_commit(pending.pop_all)
                yield
            cleanup = pending.pop_all()
            if parent is not None:
                parent.callback(cleanup.close)
        finally:
            _files.reset(token)


@contextmanager
def _actor(identity):
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute("select current_setting('lullomi.actor_id',true)")
            prev = c.fetchone()[0] or ""
            c.execute("select set_config('lullomi.actor_id',%s,true)", [str(identity)])
        yield
        with connection.cursor() as c:
            c.execute("select set_config('lullomi.actor_id',%s,true)", [prev])


def add(model, **kw):
    obj = model.objects.create(**kw)
    obj.refresh_from_db()
    return obj


def change(obj, **updates):
    changed = type(obj).objects.filter(pk=obj.pk, lock_version=obj.lock_version).update(**updates)
    require(changed == 1, 409, "version_conflict", "数据已更新，请重新读取")
    obj.refresh_from_db()
    return obj


def encode(data):
    return json.dumps(
        data, cls=DjangoJSONEncoder, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def fields(obj, names=""):
    return {k: getattr(obj, k) for k in ["id", "lock_version", *names.split()]}


def lock_project(user, project_id):
    return ensure(active(m.Project, owner_id=user, pk=project_id).select_for_update().first())


def branch(user, project_id, branch_id, lock=False):
    # 作品级与目录级写入按作品、分支顺序加锁。在锁内确认作品仍可用。
    if lock:
        lock_project(user, project_id)
    else:
        one(m.Project, owner_id=user, pk=project_id)
    qs = active(m.Branch, owner_id=user, project_id=project_id, id=branch_id)
    return ensure((qs.select_for_update() if lock else qs).first())


def scope(b):
    return {"owner_id": b.owner_id, "project_id": b.project_id, "branch_id": b.id}


def replay(req, body, perform, *, legacy_defaults=None):
    """调用方先校验资源权限。在持有事务锁时查验原响应，再校验版本。"""
    key = req.headers.get("Idempotency-Key", "")
    require(0 < len(key) <= 180, 422, "missing_idempotency_key", "需要幂等键")
    action = req.method + ":" + req.path
    etag = req.headers.get("If-Match")
    signature = digest([body, etag])
    where = {"owner_id": req.user.id, "action": action, "request_key": key}
    with connection.cursor() as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", [digest(where)])
    old = active(m.IdempotencyRecord, **where).first()
    if old:
        # 仅匹配升级前序列化补齐的默认字段，不改变新请求的指纹或执行参数。
        if old.request_hash != signature and legacy_defaults:
            signature = digest([legacy_defaults | body, etag])
        require(old.request_hash == signature, 409, "idempotency_conflict", "请求键已使用")
        return json.loads(old.result_ref)
    data = perform()
    add(m.IdempotencyRecord, **where, request_hash=signature, result_ref=encode(data))
    return data


def page(qs, names, cursor=0, limit=50):
    require(0 <= cursor and 1 <= limit <= 200)
    qs = qs if qs.ordered else qs.order_by("created_at", "id")
    rows = list(qs[cursor : cursor + limit + 1])
    return {
        "items": [fields(x, names) for x in rows[:limit]],
        "next_cursor": cursor + limit if len(rows) > limit else None,
    }
