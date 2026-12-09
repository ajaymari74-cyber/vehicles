"""Middleware for reverse-proxy HTTPS headers and shared-MySQL concurrency protection."""
import threading
import time

from django.conf import settings
from django.db import OperationalError

_MAX_DB_CONCURRENCY = max(1, int(getattr(settings, "DB_MAX_CONCURRENCY", 3)))
_DB_SEMAPHORE = threading.BoundedSemaphore(_MAX_DB_CONCURRENCY)


def _is_too_many_connections(exc: OperationalError) -> bool:
    errno = exc.args[0] if exc.args else None
    msg = str(exc).lower()
    return errno in (1040, 1203, 1226) or "max_user_connections" in msg or "too many connections" in msg


class ProxySchemeMiddleware:
    """Ensure Django sees HTTPS scheme and clean host behind TLS-terminating proxies."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        meta = request.META
        host = meta.get("HTTP_X_FORWARDED_HOST") or meta.get("HTTP_HOST") or ""
        scheme = (meta.get("HTTP_X_FORWARDED_SCHEME") or "").lower()
        proto = (meta.get("HTTP_X_FORWARDED_PROTO") or "").lower()
        port = str(meta.get("HTTP_X_FORWARDED_PORT") or "")

        if host.endswith(":443") or scheme == "https" or proto == "https" or port == "443":
            meta["HTTP_X_FORWARDED_PROTO"] = "https"
            if meta.get("HTTP_HOST", "").endswith(":443"):
                meta["HTTP_HOST"] = meta["HTTP_HOST"][:-4]
            if meta.get("HTTP_X_FORWARDED_HOST", "").endswith(":443"):
                meta["HTTP_X_FORWARDED_HOST"] = meta["HTTP_X_FORWARDED_HOST"][:-4]

        return self.get_response(request)


class SharedDbConcurrencyMiddleware:
    """Bound concurrent DB requests and retry transient max_user_connections errors."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(("/static/", "/media/")):
            return self.get_response(request)

        with _DB_SEMAPHORE:
            for attempt in range(3):
                try:
                    return self.get_response(request)
                except OperationalError as exc:
                    if attempt < 2 and _is_too_many_connections(exc):
                        time.sleep(0.25 * (attempt + 1))
                        continue
                    raise
