from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

import httpx
from django.utils.timezone import now
from ninja import Status
from pydantic import Field

from adapters import provider
from common.db import (
    Problem,
    active,
    actor,
    add,
    change,
    encode,
    ensure,
    fields,
    one,
    replay,
    require,
)
from common.model_settings import ModelSettings, model_settings, runtime_version
from common.web import Input, api

from . import models as m


class Connection(Input):
    settings: ModelSettings | None = None
    name: str = Field(min_length=1, max_length=100)
    endpoint: str = Field(max_length=1024)
    model_name: str = Field(min_length=1, max_length=200)
    protocol: Literal[
        "openai_compatible",
        "opencode_go",
        "openai_responses",
        "anthropic_messages",
        "google_generative_ai",
        "google_interactions",
        "google_vertex",
        "pi_messages",
    ] = "openai_compatible"
    secret: str = Field("", max_length=5000, pattern=r"^[ -~]*$")
    input_price: Decimal | None = Field(None, ge=0, max_digits=24, decimal_places=10)
    output_price: Decimal | None = Field(None, ge=0, max_digits=24, decimal_places=10)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")


def profile(uid, pk):
    p = one(m.ModelProfile, owner_id=uid, pk=pk)
    c = one(m.ModelConnection, owner_id=uid, id=p.connection_id)
    return _authorized_profile(c, p)


def _authorized_profile(c, p):
    require(c.authorized_version == c.endpoint_version, 403, "authorization_required")
    return c, p


def locked_profiles(
    uid: UUID, ids: set[str | UUID]
) -> list[tuple[m.ModelConnection, m.ModelProfile]]:
    # 入队已持作者锁。与配置编辑、协议切换保持连接在前、模型在后的锁序。
    profiles = active(m.ModelProfile, owner_id=uid, id__in=ids)
    connections = active(m.ModelConnection, owner_id=uid, id__in=profiles.values("connection_id"))
    parents = {c.id: c for c in connections.order_by("id").select_for_update(no_key=True)}
    # 等待编辑提交后再读模型，避免使用等待前的配置。锁一直持有到入队事务提交。
    rows = list(profiles.order_by("id").select_for_update(no_key=True))
    require(len(rows) == len(ids), 404, "not_found", "未找到可访问的模型")
    return [_authorized_profile(ensure(parents.get(p.connection_id)), p) for p in rows]


def profile_info(p):
    return fields(p, "model_name input_price output_price currency") | {
        "settings": model_settings(p).model_dump()
    }


def create_profile(c, data):
    return add(
        m.ModelProfile,
        owner_id=c.owner_id,
        connection_id=c.id,
        model_name=data.model_name,
        input_price=data.input_price,
        output_price=data.output_price,
        currency=data.currency,
        **(data.settings or ModelSettings()).storage(c.protocol),
    )


def permission(uid, project_id=None):
    pref = active(m.AuthorPreference, owner_id=uid, feature="external_allowed").first()
    require(not pref or pref.value_json is True, 403, "external_forbidden")
    if project_id:
        require(
            active(
                m.DataPolicy, owner_id=uid, project_id=project_id, external_allowed=True
            ).exists(),
            403,
            "external_forbidden",
            "该作品尚未授权模型外发",
        )


@api.post("/connections", response={201: dict})
def create_connection(request, data: Connection):
    uid = request.user.id
    endpoint = data.endpoint.rstrip("/")
    provider.address(endpoint, data.protocol, resolve=False)
    require(data.currency or (data.input_price is None and data.output_price is None))
    secret = provider.vault().encrypt(data.secret.encode()).decode() if data.secret else None
    with actor(uid):
        c = add(
            m.ModelConnection,
            owner_id=uid,
            name=data.name,
            endpoint=endpoint,
            protocol=data.protocol,
            secret_ref=secret,
            authorized_version=1,
        )
        p = create_profile(c, data)
        return Status(
            201,
            {
                "id": c.id,
                "model_profile_id": p.id,
                "secret_configured": bool(secret),
            },
        )


@api.get("/connections")
def connections(request):
    uid = request.user.id
    return {
        "items": [
            fields(c, "name endpoint protocol tested_at endpoint_version authorized_version")
            | {
                "secret_configured": bool(c.secret_ref),
                "profiles": [
                    profile_info(p)
                    for p in active(m.ModelProfile, owner_id=uid, connection_id=c.id).order_by(
                        "created_at", "id"
                    )
                ],
            }
            for c in active(m.ModelConnection, owner_id=uid)
        ],
        "next_cursor": None,
    }


@api.get("/connections/{connection_id}/models")
def connection_models(request, connection_id: UUID):
    c = one(m.ModelConnection, owner_id=request.user.id, pk=connection_id)
    require(c.authorized_version == c.endpoint_version, 403, "authorization_required")
    require(c.secret_ref, 422, "model_key_missing", "请先配置此连接的密钥")
    return {"items": provider.list_models(c)}


class ModelListInput(Input):
    endpoint: str = Field(max_length=1024)
    protocol: Literal[
        "openai_compatible",
        "opencode_go",
        "openai_responses",
        "anthropic_messages",
        "google_generative_ai",
        "google_interactions",
        "google_vertex",
        "pi_messages",
    ] = "openai_compatible"
    secret: str = Field("", max_length=5000, pattern=r"^[ -~]*$")


@api.post("/connections/models")
def connection_models_preview(request, data: ModelListInput):
    return {"items": provider.list_models_for_config(data.endpoint, data.protocol, data.secret)}


class AddProfile(Input):
    settings: ModelSettings | None = None
    model_name: str = Field(min_length=1, max_length=200)
    input_price: Decimal | None = Field(None, ge=0, max_digits=24, decimal_places=10)
    output_price: Decimal | None = Field(None, ge=0, max_digits=24, decimal_places=10)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")


@api.post("/connections/{connection_id}/profiles", response={201: dict})
def add_profile(request, connection_id: UUID, data: AddProfile):
    uid = request.user.id
    require(data.currency or (data.input_price is None and data.output_price is None))
    with actor(uid):
        c = ensure(
            active(m.ModelConnection, owner_id=uid, id=connection_id).select_for_update().first()
        )
        require(c.authorized_version == c.endpoint_version, 403, "authorization_required")

        def create():
            existing = active(
                m.ModelProfile, owner_id=uid, connection_id=c.id, model_name=data.model_name
            ).first()
            if existing:
                return {"id": existing.id, "model_profile_id": existing.id, "existing": True}
            p = create_profile(c, data)
            return {"id": p.id, "model_profile_id": p.id, "existing": False}

        payload = data.model_dump(exclude={"settings"} if data.settings is None else set())
        return Status(201, replay(request, payload, create))


class EditProfile(Input):
    lock_version: int = Field(gt=0, strict=True)
    settings: ModelSettings


@api.patch("/connections/{connection_id}/profiles/{profile_id}")
def edit_profile(request, connection_id: UUID, profile_id: UUID, data: EditProfile):
    uid = request.user.id
    with actor(uid):
        c = ensure(
            active(m.ModelConnection, owner_id=uid, id=connection_id).select_for_update().first()
        )
        require(c.authorized_version == c.endpoint_version, 403, "authorization_required")
        p = one(m.ModelProfile, owner_id=uid, connection_id=c.id, id=profile_id)

        def update():
            require(
                data.lock_version == p.lock_version,
                409,
                "version_conflict",
                "模型配置已更新，请刷新后再试",
            )
            before = model_settings(p)
            if before != data.settings:
                values = data.settings.storage(c.protocol, p)
                renamed = before.model_copy(update={"alias": data.settings.alias}) == data.settings
                if renamed:
                    values["params"]["_runtime_version"] = runtime_version(p)
                change(p, **values)
                if c.tested_at and not renamed:
                    change(c, tested_at=None)
            return profile_info(p)

        return replay(request, data.model_dump(), update)


@api.delete("/connections/{connection_id}")
def delete_connection(request, connection_id: UUID):
    with actor(request.user.id):
        change(
            one(m.ModelConnection, owner_id=request.user.id, pk=connection_id),
            is_deleted=True,
            secret_ref=None,
            authorized_version=None,
        )
    return {"ok": True}


def metering(p, usage):
    # 服务商的用量字段只作参考，缺失或异常不影响写作结果。
    usage = usage if isinstance(usage, dict) else {}

    def tokens(key):
        v = usage.get(key)
        return v if type(v) is int and 0 <= v < 2**63 else None

    ins = tokens("prompt_tokens")
    outs = tokens("completion_tokens")
    result = {
        "input_tokens": ins,
        "output_tokens": outs,
        "amount": None,
        "currency": None,
        "basis": "unknown",
    }
    currency = usage.get("currency")
    if (
        isinstance(currency, str)
        and currency.isascii()
        and len(currency) == 3
        and currency.isalpha()
    ):
        try:
            amount = Decimal(str(usage.get("cost")))
            if amount.is_finite() and 0 <= amount < 10**14:
                return result | {
                    "amount": amount.quantize(Decimal("0.0000000001")),
                    "currency": currency.upper(),
                    "basis": "provider",
                }
        except InvalidOperation:
            pass
    if None not in (ins, outs, p.input_price, p.output_price, p.currency):
        amount = (ins * p.input_price + outs * p.output_price) / 1000000
        if 0 <= amount < 10**14:
            result.update(
                amount=amount.quantize(Decimal("0.0000000001")),
                currency=p.currency,
                basis="estimated",
            )
    return result


def _probe(conn, profile):
    # 只在调用适配器时处理传输或解析异常，权限复核和回执写入异常仍向外传递。
    try:
        output, usage = provider.complete(conn, profile, "请回复 OK", lambda x: None)
    except (
        OSError,
        ValueError,
        httpx.HTTPError,
        KeyError,
        IndexError,
        EOFError,
        TypeError,
        AttributeError,
    ) as exc:
        return metering(profile, getattr(exc, "model_usage", {})) | {"status": "uncertain"}
    return metering(profile, usage) | {"status": "completed" if output else "failed"}


@api.post("/connections/{connection_id}/test")
def test_connection(request, connection_id: UUID, profile_id: UUID | None = None):
    uid = request.user.id
    permission(uid)
    target = one(
        m.ModelProfile,
        owner_id=uid,
        connection_id=connection_id,
        **({"id": profile_id} if profile_id else {}),
    )
    c, p = profile(uid, target.id)
    provider.check_window(c.protocol, p, "请回复 OK")
    provider.address(c.endpoint, c.protocol)
    # 连接测试独立于作品。先提交一次性回执，再进行网络请求。未拿到结果时禁止自动重发。
    pending = {"status": "uncertain", "model_profile_id": str(p.id), **metering(p, {})}
    with actor(uid):
        receipt = replay(request, [c.endpoint_version, p.id, runtime_version(p)], lambda: pending)
        if receipt is pending:
            row = one(
                m.IdempotencyRecord,
                owner_id=uid,
                action="POST:" + request.path,
                request_key=request.headers["Idempotency-Key"],
            )
    if receipt is pending:
        try:
            permission(uid)
            current, selected = profile(uid, p.id)
            require(
                current.endpoint_version == c.endpoint_version
                and runtime_version(selected) == runtime_version(p),
                409,
                "target_changed",
            )
            receipt |= _probe(c, p)
        except Problem as exc:
            receipt |= metering(p, getattr(exc, "model_usage", {})) | {
                "status": "failed",
                "error": exc.code,
                "http": exc.status,
            }
        with actor(uid):
            change(row, result_ref=encode(receipt))
            if receipt["status"] == "completed":
                current = (
                    active(
                        m.ModelConnection,
                        id=c.id,
                        owner_id=uid,
                        endpoint_version=c.endpoint_version,
                    )
                    .select_for_update()
                    .first()
                )
                selected = active(m.ModelProfile, owner_id=uid, connection_id=c.id, id=p.id).first()
                if current and selected and runtime_version(selected) == runtime_version(p):
                    change(current, tested_at=now())
    require(
        receipt["status"] == "completed",
        receipt.get("http", 502),
        receipt.get("error", "model_error"),
        "测试未完成",
    )
    return {"ok": True}


class Target(Input):
    endpoint: str = Field(max_length=1024)
    endpoint_version: int
    protocol: (
        Literal[
            "openai_compatible",
            "opencode_go",
            "openai_responses",
            "anthropic_messages",
            "google_generative_ai",
            "google_interactions",
            "google_vertex",
            "pi_messages",
        ]
        | None
    ) = None


class UpdateTarget(Input):
    endpoint: str = Field(max_length=1024)
    lock_version: int
    secret: str = Field("", max_length=5000, pattern=r"^[ -~]*$")
    protocol: (
        Literal[
            "openai_compatible",
            "opencode_go",
            "openai_responses",
            "anthropic_messages",
            "google_generative_ai",
            "google_interactions",
            "google_vertex",
            "pi_messages",
        ]
        | None
    ) = None


@api.patch("/connections/{connection_id}")
def replace_target(request, connection_id: UUID, data: UpdateTarget):
    endpoint = data.endpoint.rstrip("/")
    with actor(request.user.id):
        c = one(m.ModelConnection, owner_id=request.user.id, id=connection_id)
        require(c.lock_version == data.lock_version, 409, "version_conflict")
        previous = c.protocol
        protocol = data.protocol or c.protocol or "openai_compatible"
        provider.address(endpoint, protocol, resolve=False)
        secret = provider.vault().encrypt(data.secret.encode()).decode() if data.secret else None
        change(
            c,
            endpoint=endpoint,
            protocol=protocol,
            endpoint_version=c.endpoint_version + 1,
            secret_ref=secret,
            authorized_version=None,
            tested_at=None,
        )
        if previous != protocol:
            for p in active(m.ModelProfile, owner_id=request.user.id, connection_id=c.id):
                before = model_settings(p)
                after = before.for_protocol(protocol)
                if before != after:
                    change(p, **after.storage(protocol, p))
        return fields(c, "endpoint protocol endpoint_version authorized_version")


@api.post("/connections/{connection_id}/authorize")
def authorize_target(request, connection_id: UUID, data: Target):
    c = one(m.ModelConnection, owner_id=request.user.id, id=connection_id)
    require(
        c.endpoint == data.endpoint
        and c.endpoint_version == data.endpoint_version
        and (data.protocol is None or c.protocol == data.protocol),
        409,
        "target_changed",
    )
    provider.address(c.endpoint, c.protocol)
    with actor(request.user.id):
        change(c, authorized_version=c.endpoint_version)
        return fields(c, "endpoint protocol endpoint_version authorized_version")
