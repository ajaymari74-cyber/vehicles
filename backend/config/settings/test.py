"""Test settings using isolated local SQLite so pytest runs without cloud DB DDL privileges."""
from .local import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / ".pytest_cache" / "test_db.sqlite3",  # noqa: F405
        "CONN_MAX_AGE": 0,
        "OPTIONS": {
            "timeout": 20,
        },
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]
