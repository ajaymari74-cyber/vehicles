"""Local development settings."""
from .base import *

DEBUG = True
CORS_ALLOW_ALL_ORIGINS = True
ALLOWED_HOSTS = ["*"]

# Relax auth throttle during local automated test runs if desired via override, keep active by default
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
