"""WSGI config for MotoSpare."""
import io
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

_django_app = get_wsgi_application()


def application(environ, start_response):
    """Buffer chunked request bodies when reverse proxies omit Content-Length."""
    method = environ.get("REQUEST_METHOD", "")
    transfer_encoding = environ.get("HTTP_TRANSFER_ENCODING", "").lower()
    if (
        method in ("POST", "PUT", "PATCH", "DELETE")
        and not environ.get("CONTENT_LENGTH")
        and "chunked" in transfer_encoding
    ):
        stream = environ.get("wsgi.input")
        if stream is not None:
            chunks = []
            total = 0
            max_bytes = 25 * 1024 * 1024
            while total < max_bytes:
                chunk = stream.read(65536)
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            body = b"".join(chunks)
            environ["wsgi.input"] = io.BytesIO(body)
            environ["CONTENT_LENGTH"] = str(len(body))
    return _django_app(environ, start_response)
