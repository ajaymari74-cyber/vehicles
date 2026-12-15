"""Role-based permission classes for MotoSpare."""
from rest_framework.permissions import SAFE_METHODS, BasePermission


def _is_admin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.role in ("admin", "shopkeeper") or user.is_superuser)
    )


def _is_shop_staff(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.role in ("admin", "shopkeeper", "staff") or user.is_superuser)
    )


class IsShopkeeper(BasePermission):
    """Allows access only to authenticated admin/shopkeeper users."""

    message = "Only admins/shopkeepers can perform this action."

    def has_permission(self, request, view) -> bool:
        return _is_admin(request.user)


class IsShopkeeperOrStaff(BasePermission):
    """Allows access to admin/shopkeeper and staff users."""

    message = "Shop staff or admin access required."

    def has_permission(self, request, view) -> bool:
        return _is_shop_staff(request.user)


class IsShopkeeperOrReadOnly(BasePermission):
    """Public read access; write access restricted to admins/shopkeepers."""

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return _is_admin(request.user)


class IsOwnerOrAdmin(BasePermission):
    """Object-level permission allowing owners or admin/staff."""

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if _is_shop_staff(user):
            return True
        owner = getattr(obj, "user", None) or getattr(obj, "customer", None)
        return owner == user


class IsCustomerOnly(BasePermission):
    """Blocks online shopping cart & checkout endpoints for shopkeeper/admin/staff accounts."""

    message = (
        "Online shopping cart and checkout are for customers only. "
        "Shopkeepers and staff must use Counter Billing (/api/v1/shop/counter-bill/ or /api/v1/pos/bills/)."
    )

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return not _is_shop_staff(user)
