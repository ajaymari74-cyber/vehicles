"""Inventory URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.inventory.views import (
    PartStockAdjustView,
    PartStockHistoryView,
    PurchaseOrderViewSet,
    StockMovementViewSet,
    SupplierViewSet,
)

router = DefaultRouter()
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("purchase-orders", PurchaseOrderViewSet, basename="purchase-order")
router.register("stock-movements", StockMovementViewSet, basename="stock-movement")

urlpatterns = [
    path("parts/<int:pk>/adjust-stock/", PartStockAdjustView.as_view(), name="part-adjust-stock"),
    path("parts/<int:pk>/stock-history/", PartStockHistoryView.as_view(), name="part-stock-history"),
    path("", include(router.urls)),
]
