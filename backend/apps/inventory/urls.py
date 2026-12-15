"""Inventory URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.inventory.views import (
    PartStockAdjustView,
    PartStockHistoryView,
    PurchaseOrderViewSet,
    ShopAvailabilityView,
    ShopLocationHistoryView,
    ShopLocationLookupView,
    ShopMoveLocationView,
    ShopProductDetailView,
    ShopStocktakeCountView,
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
    # Prompt v2 unified /shop/* endpoints
    path("shop/products/<int:pk>/", ShopProductDetailView.as_view(), name="shop-product-detail"),
    path("shop/products/<int:pk>/availability/", ShopAvailabilityView.as_view(), name="shop-product-availability"),
    path("shop/products/<int:pk>/location/", ShopMoveLocationView.as_view(), name="shop-product-location"),
    path("shop/products/<int:pk>/stocktake/", ShopStocktakeCountView.as_view(), name="shop-product-stocktake"),
    path("shop/products/<int:pk>/location-history/", ShopLocationHistoryView.as_view(), name="shop-location-history"),
    path("shop/barcode/<str:code>/", StaffBarcodeLookupView.as_view(), name="shop-barcode"),
    path("shop/location/", ShopLocationLookupView.as_view(), name="shop-location-query"),
    path("shop/location/<str:shelf>/<str:rack>/", ShopLocationLookupView.as_view(), name="shop-location"),
    path("shop/stock-adjust/", StaffStockAdjustView.as_view(), name="shop-stock-adjust"),
    path("shop/counter-bill/", StaffCounterBillView.as_view(), name="shop-counter-bill"),
    path("", include(router.urls)),
]
