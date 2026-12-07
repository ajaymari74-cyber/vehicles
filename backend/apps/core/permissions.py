"""Role-based permission classes for MotoSpare."""
from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsShopkeeper(BasePermission):
    """Allows access only to authenticated shopkeeper/admin users."""

    message = "Only shopkeepers can perform this action."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.role == "shopkeeper" or user.is_superuser)
        )


class IsShopkeeperOrStaff(BasePermission):
    """Allows access to shopkeepers and staff users."""

    message = "Shopkeeper or staff access required."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.role in ("shopkeeper", "staff") or user.is_superuser)
        )


class IsShopkeeperOrReadOnly(BasePermission):
    """Public read access; write access restricted to shopkeepers."""

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and (user.role == "shopkeeper" or user.is_superuser)
        )


class IsOwnerOrAdmin(BasePermission):
    """Object-level permission allowing owners or shopkeeper/staff."""

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.role in ("shopkeeper", "staff") or user.is_superuser:
            return True
        owner = getattr(obj, "user", None) or getattr(obj, "customer", None)
        return owner == user
