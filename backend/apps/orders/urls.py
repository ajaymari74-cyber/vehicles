"""Orders, Cart, Garage, Wishlist, Checkout, and POS URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.orders.views import (
    CartItemDetailView,
    CartItemsView,
    CartView,
    CheckoutView,
    CouponValidateView,
    GarageVehicleViewSet,
    OrderViewSet,
    POSBillView,
    WishlistViewSet,
)

router = DefaultRouter()
router.register("garage", GarageVehicleViewSet, basename="garage")
router.register("wishlist", WishlistViewSet, basename="wishlist")
router.register("orders", OrderViewSet, basename="order")

urlpatterns = [
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/items/", CartItemsView.as_view(), name="cart-items"),
    path("cart/items/<int:pk>/", CartItemDetailView.as_view(), name="cart-item-detail"),
    path("coupons/validate/", CouponValidateView.as_view(), name="coupon-validate"),
    path("checkout/", CheckoutView.as_view(), name="checkout"),
    path("pos/bills/", POSBillView.as_view(), name="pos-bills"),
    path("", include(router.urls)),
]
