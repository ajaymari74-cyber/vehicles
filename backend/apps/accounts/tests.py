"""Phase 1 tests for auth, JWT lifecycle, permissions, and health check."""
import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.mark.django_db
def test_health_check(api_client: APIClient) -> None:
    resp = api_client.get(reverse("health-check"))
    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["status"] == "ok"
    assert resp.data["database"] == "connected"


@pytest.mark.django_db
def test_register_login_me_refresh_logout(api_client: APIClient) -> None:
    register_resp = api_client.post(
        reverse("auth-register"),
        {
            "phone": "+919000000001",
            "email": "rider@example.com",
            "name": "Arun Kumar",
            "password": "StrongPassword#123",
        },
        format="json",
    )
    assert register_resp.status_code == status.HTTP_201_CREATED
    assert register_resp.data["user"]["role"] == UserRole.CUSTOMER
    access = register_resp.data["tokens"]["access"]
    assert register_resp.data["tokens"]["refresh"]

    # Me endpoint
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    me_resp = api_client.get(reverse("auth-me"))
    assert me_resp.status_code == status.HTTP_200_OK
    assert me_resp.data["phone"] == "+919000000001"

    # Login by email
    api_client.credentials()
    login_resp = api_client.post(
        reverse("auth-login"),
        {"identifier": "rider@example.com", "password": "StrongPassword#123"},
        format="json",
    )
    assert login_resp.status_code == status.HTTP_200_OK
    new_refresh = login_resp.data["tokens"]["refresh"]

    # Refresh token
    refresh_resp = api_client.post(
        reverse("auth-refresh"),
        {"refresh": new_refresh},
        format="json",
    )
    assert refresh_resp.status_code == status.HTTP_200_OK
    rotated_refresh = refresh_resp.data["refresh"]

    # Logout blacklists refresh token
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {refresh_resp.data['access']}")
    logout_resp = api_client.post(
        reverse("auth-logout"),
        {"refresh": rotated_refresh},
        format="json",
    )
    assert logout_resp.status_code == status.HTTP_200_OK

    reuse_resp = api_client.post(
        reverse("auth-refresh"),
        {"refresh": rotated_refresh},
        format="json",
    )
    assert reuse_resp.status_code == status.HTTP_401_UNAUTHORIZED
    assert reuse_resp.data["success"] is False


@pytest.mark.django_db
def test_staff_management_requires_shopkeeper(api_client: APIClient) -> None:
    customer = User.objects.create_user(
        phone="+919000000002",
        password="StrongPassword#123",
        name="Customer",
        role=UserRole.CUSTOMER,
    )
    shopkeeper = User.objects.create_user(
        phone="+919000000003",
        password="StrongPassword#123",
        name="Owner",
        role=UserRole.SHOPKEEPER,
    )

    api_client.force_authenticate(user=customer)
    denied = api_client.get("/api/staff/")
    assert denied.status_code == status.HTTP_403_FORBIDDEN
    assert denied.data["success"] is False

    api_client.force_authenticate(user=shopkeeper)
    allowed = api_client.get("/api/staff/")
    assert allowed.status_code == status.HTTP_200_OK
