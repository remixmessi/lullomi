import secrets
from datetime import timedelta
from ipaddress import ip_address
from typing import Literal
from uuid import UUID

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.hashers import make_password
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.middleware.csrf import get_token
from django.utils.timezone import now
from ninja import Body, Status
from pydantic import Field

from common.db import (
    SYSTEM,
    Problem,
    active,
    actor,
    add,
    change,
    digest,
    ensure,
    fields,
    one,
    page,
    require,
)
from common.web import Input, api

from . import automation, capacity, maintenance
from . import models as m


class Login(Input):
    username: str = Field(min_length=1, max_length=320)
    remember: bool = True
    shared: bool = False
    password: str = Field(min_length=1, max_length=200)


class Password(Input):
    password: str = Field(min_length=8, max_length=200)


class ProfileEdit(Input):
    display_name: str = Field(min_length=1, max_length=80)
    avatar: Literal["initial", "forest", "harbor", "sunset"]
    lock_version: int = Field(ge=1)


class PasswordChange(Password):
    current_password: str = Field(min_length=1, max_length=200)


class Register(Password):
    username: str = Field(pattern=r"^[\w.-]{3,60}$")
    display_name: str | None = Field(None, max_length=80)
    email: str | None = None
    invite_code: str | None = None


class Reset(Password):
    token: str
    method: Literal["email", "code"] | None = None
    username: str | None = Field(None, max_length=320)


class Token(Input):
    token: str


class Email(Input):
    email: str
    purpose: Literal["verify_email", "reset_password"] | None = None


class Retention(Input):
    daily: int = Field(14, ge=1, le=3650)
    weekly: int = Field(8, ge=1, le=520)
    monthly: int = Field(6, ge=1, le=120)


class Policy(Input):
    backup_time_utc: str | None = Field(None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    retention: Retention | None = None
    registration_mode: str | None = None
    verify_email: bool | None = None
    mail_reset: bool | None = None
    worker_limit: int | None = Field(None, ge=1, le=8)
    upload_bytes: int | None = Field(None, gt=0)
    storage_bytes: int | None = Field(None, gt=0)
    resource_profile: str | None = None


class Invite(Input):
    days: int = Field(7, ge=1, le=90)


def policy():
    return one(m.SitePolicy)


def admin(request):
    require(request.user.is_staff, 403, "action_forbidden", "需要站点管理权限")


def issue(uid, kind, email=None):
    code = secrets.token_urlsafe(32)
    active(m.AccountRecovery, owner_id=uid, kind=kind, used_at=None, revoked_at=None).update(
        revoked_at=now()
    )
    add(
        m.AccountRecovery,
        owner_id=uid,
        kind=kind,
        token_digest=digest(code),
        target_email=email,
        expires_at=now() + timedelta(minutes=30) if email else None,
    )
    if email:
        transaction.on_commit(
            lambda: send_mail(
                "Lullomi 账号验证", code, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=True
            )
        )
    return code


def auth_source(request) -> str:
    peer = request.META.get("REMOTE_ADDR") or "unknown"
    if peer in settings.REAL_IP_PROXIES:
        value = request.META.get("HTTP_X_REAL_IP", "").strip()
        if "%" not in value:
            try:
                return str(ip_address(value))
            except ValueError:
                pass
    return peer


def limit_auth(request, action: str, account: str, maximum: int, seconds: int) -> str:
    # 固定按来源、账号的顺序锁定。先提交计数，再向外报告拒绝或执行昂贵的密码操作。
    stamp = now()
    name = account.strip().casefold()
    ip = auth_source(request)
    buckets = m.RateLimitBucket.objects
    with actor(SYSTEM):
        for dimension in ("ip", "account"):
            if dimension == "account" and action == "login" and "@" in name:
                # 邮箱与用户名共用同一账号额度，未知邮箱仍走正常认证流程。
                name = (
                    active(m.Account, email=name, account_kind="author")
                    .values_list("username", flat=True)
                    .first()
                    or name
                )
            key = digest([action, dimension, ip if dimension == "ip" else name])
            bucket, created = buckets.select_for_update().get_or_create(
                key=f"{action}:{key}", defaults={"window_start": stamp, "attempts": 1}
            )
            if created:
                continue
            if bucket.window_start <= stamp - timedelta(seconds=seconds):
                change(bucket, window_start=stamp, attempts=1)
            elif bucket.attempts >= maximum:
                break
            else:
                change(bucket, attempts=bucket.attempts + 1)
        else:
            # 只回收超过最长窗口的旧键，限制单次清理量并跳过其他请求正使用的行。
            expired = list(
                buckets.select_for_update(skip_locked=True)
                .filter(window_start__lte=stamp - timedelta(hours=1))
                .order_by("window_start")
                .values_list("id", flat=True)[:64]
            )
            if expired:
                buckets.filter(pk__in=expired).delete()
            return name
    raise Problem(429, "rate_limited", "请求过于频繁，请稍后重试")


@api.get("/auth/csrf", auth=None)
def csrf(request):
    return {"csrf_token": get_token(request)}


@api.get("/auth/options", auth=None)
def options(request):
    p = policy()
    return {
        "registration_mode": p.registration_mode,
        "verify_email": p.verify_email,
        "mail_reset": p.mail_reset,
    }


@api.post("/auth/register", auth=None, response={201: dict})
def register(request, data: Register):
    limit_auth(request, "register", data.username, settings.REGISTER_LIMIT, 3600)
    email = data.email.strip().casefold() if data.email else None
    if email:
        validate_email(email)
    hashed = make_password(data.password)
    with actor(SYSTEM):
        p = ensure(active(m.SitePolicy).select_for_update().first())
        require(p.registration_mode != "closed", 403, "registration_closed")
        require(not p.verify_email or email)
        if p.registration_mode == "invite":
            invite = (
                active(
                    m.Invite,
                    token_digest=digest(data.invite_code),
                    revoked_at=None,
                    redeemed_at=None,
                    expires_at__gt=now(),
                )
                .select_for_update()
                .first()
            )
            require(invite, 403, "invite_required")
        a = add(
            m.Account,
            username=data.username.casefold(),
            display_name=data.display_name or data.username,
            email=email,
            password=hashed,
        )
        if p.registration_mode == "invite":
            change(invite, redeemed_by=a.id, redeemed_at=now())
        if p.verify_email:
            issue(a.id, "verify_email", email)
        return Status(
            201,
            {
                "id": a.id,
                "verify_email": p.verify_email,
                "recovery_code": issue(a.id, "recovery_code"),
            },
        )


@api.post("/auth/login", auth=None)
def sign_in(request, data: Login):
    name = limit_auth(request, "login", data.username, settings.LOGIN_LIMIT, 900)
    with actor(SYSTEM):
        a = authenticate(request, username=name, password=data.password)
    require(a, 401, "invalid_credentials", "用户名或密码错误")
    require(
        not policy().verify_email or a.email_verified_at or a.is_staff, 403, "verification_required"
    )
    with actor(a.id):
        login(request, a)
        request.session.set_expiry(0 if data.shared or not data.remember else None)
        ref = digest(request.session.session_key)
        m.DeviceSession.objects.update_or_create(
            owner_id=a.id,
            session_ref=ref,
            defaults={
                "device_label": "Web · 共享设备" if data.shared else "Web",
                "last_seen": now(),
                "expires_at": request.session.get_expiry_date(),
            },
        )
    return {"id": a.id, "csrf_token": get_token(request)}


@api.post("/auth/logout")
def sign_out(request):
    with actor(request.user.id):
        active(
            m.DeviceSession,
            owner_id=request.user.id,
            session_ref=digest(request.session.session_key),
        ).update(revoked_at=now())
    logout(request)
    return {"ok": True}


@api.post("/auth/recovery", auth=None)
def recover(request, data: Email):
    with actor(SYSTEM):
        a = (
            active(m.Account, email=data.email.strip().casefold(), account_kind="author")
            .select_for_update()
            .first()
        )
        if a:
            site = policy()
            if (
                not a.email_verified_at
                and site.verify_email
                and data.purpose in (None, "verify_email")
            ):
                issue(a.id, "verify_email", a.email)
            elif (
                a.email_verified_at and site.mail_reset and data.purpose in (None, "reset_password")
            ):
                issue(a.id, "reset_password", a.email)
    return {"ok": True}


def consume(code, kinds):
    # Match the account-first lock order used when issuing and rotating codes.
    tokens = active(
        m.AccountRecovery, token_digest=digest(code), kind__in=kinds, revoked_at=None, used_at=None
    )
    uid = tokens.values_list("owner_id", flat=True).first()
    require(uid)
    a = ensure(active(m.Account, pk=uid, account_kind="author").select_for_update().first())
    rec = tokens.filter(owner_id=uid).select_for_update().first()
    require(rec and (not rec.expires_at or rec.expires_at > now()))
    require(not rec.target_email or rec.target_email == a.email)
    change(rec, used_at=now())
    return a


@api.post("/auth/verify", auth=None)
def verify(request, data: Token):
    with actor(SYSTEM):
        change(consume(data.token, ["verify_email"]), email_verified_at=now())
    return {"ok": True}


@api.post("/auth/reset", auth=None)
def reset(request, data: Reset):
    with actor(SYSTEM):
        if data.method == "code":
            require(data.username and data.username.strip())
            a = consume(data.token, ["recovery_code"])
            # A mismatch rolls back the token update in the same transaction.
            require(a.username == data.username.strip().casefold())
        else:
            require(data.username is None)
            kinds = (
                ["reset_password"]
                if data.method == "email"
                else ["reset_password", "recovery_code"]
            )
            a = consume(data.token, kinds)
        change(a, password=make_password(data.password))
        active(m.DeviceSession, owner_id=a.id, revoked_at=None).update(revoked_at=now())
        active(m.AccountRecovery, owner_id=a.id, used_at=None, revoked_at=None).update(
            revoked_at=now()
        )
    return {"ok": True}


def verify_current_password(request, password):
    author = ensure(
        active(m.Account, pk=request.user.id, account_kind="author").select_for_update().first()
    )
    require(author.check_password(password), 403, "action_forbidden", "当前密码不正确")
    return author


@api.post("/me/password")
def update_password(request, data: PasswordChange):
    with actor(request.user.id):
        author = verify_current_password(request, data.current_password)
        require(
            data.password != data.current_password,
            422,
            "same_password",
            "请输入与当前密码不同的新密码",
        )
        change(author, password=make_password(data.password))
        active(m.DeviceSession, owner_id=author.id, revoked_at=None).update(revoked_at=now())
        active(
            m.AccountRecovery,
            owner_id=author.id,
            kind__in=["reset_password", "recovery_code"],
            used_at=None,
            revoked_at=None,
        ).update(revoked_at=now())
    logout(request)
    return {"ok": True}


@api.post("/me/recovery-code/rotate")
def rotate(request, data: Password):
    with actor(request.user.id):
        verify_current_password(request, data.password)
        return {"code": issue(request.user.id, "recovery_code")}


@api.patch("/me")
def edit_profile(request, data: ProfileEdit):
    with actor(request.user.id):
        a = ensure(
            active(m.Account, pk=request.user.id, account_kind="author").select_for_update().first()
        )
        require(data.lock_version == a.lock_version, 409, "version_conflict")
        require(data.display_name.strip())
        change(a, display_name=data.display_name.strip())
        m.AuthorPreference.objects.update_or_create(
            owner_id=a.id,
            feature="avatar",
            is_deleted=False,
            defaults={"value_json": data.avatar, "feature_enabled": True},
        )
        return profile(a)


@api.get("/me")
def me(request):
    return profile(request.user)


def profile(a):
    prefs = dict(
        active(m.AuthorPreference, owner_id=a.id)
        .exclude(feature__startswith="archived_agent:")
        .values_list("feature", "value_json")
    )
    prefs["auto_trigger"] = automation.normalize(prefs.get("auto_trigger", {"preset": "balanced"}))
    return fields(a, "username display_name email email_verified_at is_staff") | {
        "preferences": prefs
    }


@api.patch("/me/preferences")
def preferences(request, data: Body[dict]):
    require(
        set(data)
        <= {
            "theme",
            "layout",
            "auto_trigger",
            "writing_mode",
            "timezone",
            "default_model",
            "external_allowed",
        }
        and all(v is not None or k == "default_model" for k, v in data.items())
    )
    if "timezone" in data:
        from .ops import zone

        zone(data["timezone"])
    if "external_allowed" in data:
        require(type(data["external_allowed"]) is bool)
    with actor(request.user.id):
        active(m.Account, pk=request.user.id).select_for_update().get()
        automation.update_preferences(request.user.id, data)
        for k, v in data.items():
            pref = active(m.AuthorPreference, owner_id=request.user.id, feature=k).first()
            if pref:
                if pref.value_json != v:
                    change(pref, value_json=v, feature_enabled=bool(v))
            else:
                add(
                    m.AuthorPreference,
                    owner_id=request.user.id,
                    feature=k,
                    feature_enabled=bool(v),
                    value_json=v,
                )
    return me(request)


@api.get("/me/devices")
def devices(request, cursor: int = 0, limit: int = 50):
    return page(
        active(m.DeviceSession, owner_id=request.user.id),
        "device_label trusted last_seen revoked_at",
        cursor,
        limit,
    )


@api.get("/admin/policy")
def get_policy(request):
    admin(request)
    obj = policy()
    return fields(
        obj,
        "registration_mode verify_email mail_reset worker_limit upload_bytes storage_bytes resource_profile",
    ) | {
        "retention": maintenance.retention_counts(obj.retention),
        "backup_time_utc": obj.retention.get("backup_time_utc", "00:00"),
        "backup_configured": maintenance.backup_configured(),
        "recommendation": capacity.detect(),
    }


@api.patch("/admin/policy")
def update_policy(request, data: Policy):
    admin(request)
    obj = policy()
    values = data.model_dump(exclude_none=True)
    require(
        values
        and values.get("registration_mode", obj.registration_mode) in ("open", "closed", "invite")
    )
    if "retention" in values or "backup_time_utc" in values:
        values["retention"] = obj.retention | values.get("retention", {})
        if "backup_time_utc" in values:
            values["retention"]["backup_time_utc"] = values.pop("backup_time_utc")
    if "resource_profile" in values:
        require(values["resource_profile"] in capacity.WORKERS)
        if values["resource_profile"] != obj.resource_profile:
            values.setdefault("worker_limit", capacity.WORKERS[values["resource_profile"]])
    require(
        values.get("upload_bytes", obj.upload_bytes)
        <= values.get("storage_bytes", obj.storage_bytes)
    )
    mail = values.get("verify_email", obj.verify_email) or values.get("mail_reset", obj.mail_reset)
    require(
        not mail or (settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL),
        422,
        "missing_mail_config",
    )
    if mail:
        from smtplib import SMTPException

        from django.core.mail import get_connection

        from common.db import Problem

        try:
            with get_connection(fail_silently=False):
                pass
        except (OSError, SMTPException):
            raise Problem(503, "mail_unavailable") from None
    with actor(request.user.id):
        change(obj, **values, smtp_ref="environment" if mail else None)
        audit(request, "policy_updated", obj.id)
    return get_policy(request)


@api.get("/admin/invites")
def invites(request, cursor: int = 0, limit: int = 50):
    admin(request)
    return page(
        active(m.Invite).order_by("-created_at", "id"),
        "created_at expires_at redeemed_at revoked_at",
        cursor,
        limit,
    )


@api.post("/admin/invites")
def invite(request, data: Invite):
    admin(request)
    code = secrets.token_urlsafe(24)
    with actor(request.user.id):
        obj = add(
            m.Invite,
            issuer_id=request.user.id,
            token_digest=digest(code),
            expires_at=now() + timedelta(days=data.days),
        )
        audit(request, "invite_created", obj.id, "invite")
    return {"id": obj.id, "code": code}


@api.post("/admin/invites/{invite_id}/revoke")
def revoke_invite(request, invite_id: UUID):
    admin(request)
    with actor(request.user.id):
        change(one(m.Invite, pk=invite_id, redeemed_at=None, revoked_at=None), revoked_at=now())
        audit(request, "invite_revoked", invite_id, "invite")
    return {"ok": True}


@api.post("/me/devices/{device_id}/revoke")
def revoke_device(request, device_id: UUID):
    with actor(request.user.id):
        d = one(m.DeviceSession, pk=device_id, owner_id=request.user.id)
        change(d, revoked_at=now())
    return {"ok": True}


class Access(Input):
    enabled: bool


def audit(request, action, key, kind="account"):
    add(
        m.AuditEvent,
        actor_id=request.user.id,
        action=action,
        target_kind=kind,
        target_id=key,
        outcome="success",
        request_id=UUID(request.trace),
        occurred_at=now(),
    )


@api.get("/admin/authors")
def authors(request, cursor: int = 0, limit: int = 50):
    admin(request)
    return page(
        m.Account.objects.filter(account_kind="author", is_deleted=False),
        "username display_name is_enabled is_staff created_at",
        cursor,
        limit,
    )


@api.patch("/admin/authors/{author_id}")
def author_access(request, author_id: UUID, data: Access):
    admin(request)
    require(author_id != request.user.id, 409, "own_account")
    with actor(request.user.id):
        account = ensure(
            m.Account.objects.filter(
                pk=author_id, account_kind="author", is_deleted=False, is_staff=False
            )
            .select_for_update()
            .first()
        )
        change(account, is_enabled=data.enabled)
        if not data.enabled:
            active(m.DeviceSession, owner_id=author_id, revoked_at=None).update(revoked_at=now())
            active(
                m.Task,
                owner_id=author_id,
                status__in=["queued", "running", "paused", "awaiting_confirmation"],
            ).update(status="cancelled")
        audit(request, "enable" if data.enabled else "disable", account.id)
        return fields(account, "is_enabled")


@api.get("/admin/audit")
def audit_log(request, cursor: int = 0, limit: int = 50):
    admin(request)
    return page(
        active(m.AuditEvent).order_by("-occurred_at"),
        "actor_id action target_id outcome request_id occurred_at",
        cursor,
        limit,
    )
