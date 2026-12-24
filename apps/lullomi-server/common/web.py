import logging
from time import monotonic
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.utils.deprecation import MiddlewareMixin
from ninja import Schema
from ninja.errors import AuthenticationError, HttpError
from ninja.errors import ValidationError as NinjaValidation
from ninja.security.session import SessionAuth
from pydantic import ConfigDict

from .contract import ContractAPI
from .db import Problem
from .logs import request_id


class Input(Schema):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class ApiCsrf(MiddlewareMixin):
    def process_request(self, request):
        if request.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
            return CsrfViewMiddleware(lambda r: None).process_view(request, lambda r: None, (), {})


class RequestContext(MiddlewareMixin):
    def process_request(self, request):
        request.trace = uuid4().hex
        request.started_at = monotonic()
        request_id.set(request.trace)

    def process_exception(self, request, exception):
        request.error_category = type(exception).__name__

    def process_response(self, request, response):
        request_id.set("-")
        response["X-Request-ID"] = request.trace
        method = (
            request.method
            if request.method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD")
            else "other"
        )
        logging.getLogger("lullomi.http").info(
            "request_complete request_id=%s method=%s operation=%s status=%s duration_ms=%d error=%s",
            request.trace,
            method,
            getattr(request.resolver_match, "view_name", "-"),
            response.status_code,
            int((monotonic() - request.started_at) * 1000),
            getattr(request, "error_category", "HttpError" if response.status_code >= 400 else "-"),
        )
        if not request.path.startswith("/assets/") or not response.has_header("Cache-Control"):
            response["Cache-Control"] = "no-store"
        return response


def error(request, status, code, message):
    return JsonResponse(
        {
            "code": code,
            "message": message,
            "request_id": getattr(request, "trace", uuid4().hex),
            "retryable": status in (429, 503),
        },
        status=status,
    )


def csrf_failure(request, reason=""):
    return error(request, 403, "csrf_failed", "请刷新会话凭证")


def current_device(request):
    from django.utils.timezone import now

    from domains.models import DeviceSession

    from .db import active, digest

    return active(
        DeviceSession,
        owner_id=request.user.id,
        session_ref=digest(request.session.session_key),
        revoked_at=None,
        expires_at__gt=now(),
    ).first()


class DeviceAuth(SessionAuth):
    def authenticate(self, request, key):
        if super().authenticate(request, key) and current_device(request):
            return request.user
        return None


api = ContractAPI(title="Lullomi", version="1.0", auth=DeviceAuth(), docs_url=None)


@api.exception_handler(Problem)
def problem(request, exc):
    return error(request, exc.status, exc.code, exc.message)


@api.exception_handler(AuthenticationError)
def expired(request, exc):
    return error(request, 401, "session_expired", "请登录")


@api.exception_handler(HttpError)
def invalid_http(request, exc):
    return error(request, exc.status_code, "invalid_request", "请求无效")


@api.exception_handler(NinjaValidation)
@api.exception_handler(ValidationError)
def invalid(request, exc):
    return error(request, 422, "invalid_input", "请检查输入字段和格式")


@api.exception_handler(IntegrityError)
def duplicate(request, exc):
    return error(request, 409, "conflict", "记录冲突")


P = "/projects/{project_id}"
B = P + "/branches/{branch_id}"
C = B + "/chapters/{chapter_id}"
T = B + "/tasks/{task_id}"
