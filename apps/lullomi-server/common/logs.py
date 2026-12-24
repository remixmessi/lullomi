"""Django 的原始异常、SQL 参数和 URL 不能直接进入运维日志。"""

import logging
from contextvars import ContextVar

request_id = ContextVar("request_id", default="-")


class SafeError(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        request = getattr(record, "request", None)
        category = getattr(request, "error_category", None)
        if record.exc_info and record.exc_info[0]:
            category = record.exc_info[0].__name__
        record.msg = "%s request_id=%s status=%s error=%s"
        record.args = (
            record.name,
            getattr(request, "trace", request_id.get()),
            getattr(record, "status_code", "-"),
            category or ("DatabaseError" if record.name.startswith("django.db") else "HttpError"),
        )
        record.exc_info = record.exc_text = record.stack_info = None
        return True
