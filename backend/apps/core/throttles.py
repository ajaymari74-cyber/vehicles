"""Rate throttling classes for authentication and sensitive endpoints."""
from rest_framework.throttling import AnonRateThrottle


class AuthRateThrottle(AnonRateThrottle):
    """Strict rate limit for login/register endpoints."""

    scope = "auth"
