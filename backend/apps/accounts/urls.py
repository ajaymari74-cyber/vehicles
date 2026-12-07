"""Account & Auth URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.accounts.views import (
    AddressViewSet,
    ChangePasswordView,
    CustomerViewSet,
    LoginView,
    LogoutView,
    MeView,
    RegisterView,
    StaffViewSet,
    ThrottledTokenRefreshView,
)

router = DefaultRouter()
router.register("addresses", AddressViewSet, basename="address")
router.register("customers", CustomerViewSet, basename="customer")
router.register("staff", StaffViewSet, basename="staff")

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/refresh/", ThrottledTokenRefreshView.as_view(), name="auth-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("auth/change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("", include(router.urls)),
]
