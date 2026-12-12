"""Inventory URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.inventory.views import (
    PartStockAdjustView,
    PartStockHistoryView,
    PurchaseOrderViewSet,
    StaffBarcodeLookupView,
    StaffCounterBillView,
    StaffPartsView,
    StaffStockAdjustView,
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
    path("staff/parts/", StaffPartsView.as_view(), name="staff-parts"),
    path("staff/parts/by-barcode/<str:code>/", StaffBarcodeLookupView.as_view(), name="staff-barcode"),
    path("staff/stock-adjust/", StaffStockAdjustView.as_view(), name="staff-stock-adjust"),
    path("staff/counter-bill/", StaffCounterBillView.as_view(), name="staff-counter-bill"),
    path("", include(router.urls)),
]
