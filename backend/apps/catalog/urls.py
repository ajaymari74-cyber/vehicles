"""Catalog URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.catalog.views import (
    AdminFetchCatalogImagesView,
    AdminImageIssuesView,
    AdminSeedCatalogView,
    AuditLogViewSet,
    BannerViewSet,
    BrandViewSet,
    CMSPageDetailView,
    CMSPageViewSet,
    CouponViewSet,
    GlobalSearchView,
    HomeFeedView,
    NotifyMeView,
    PartCategoryViewSet,
    PartRequestViewSet,
    PartViewSet,
    ShopEnquiryListView,
    ShopEnquiryView,
    ShopInfoView,
    ShopSettingsAdminView,
    UpcomingStockListView,
    UpcomingStockViewSet,
    VehicleModelViewSet,
    VehicleTypeViewSet,
    VehicleVariantViewSet,
)

router = DefaultRouter()
router.register("vehicle-types", VehicleTypeViewSet, basename="vehicle-type")
router.register("brands", BrandViewSet, basename="brand")
router.register("models", VehicleModelViewSet, basename="vehicle-model")
router.register("variants", VehicleVariantViewSet, basename="vehicle-variant")
router.register("categories", PartCategoryViewSet, basename="part-category")
router.register("parts", PartViewSet, basename="part")
router.register("products", PartViewSet, basename="product")
router.register("upcoming-stocks", UpcomingStockViewSet, basename="upcoming-stocks")
router.register("banners", BannerViewSet, basename="banner")
router.register("coupons", CouponViewSet, basename="coupon")
router.register("cms-pages", CMSPageViewSet, basename="cms-pages")
router.register("shop/part-request", PartRequestViewSet, basename="shop-part-request")
router.register("admin/audit-log", AuditLogViewSet, basename="admin-audit-log")

urlpatterns = [
    path("home/", HomeFeedView.as_view(), name="catalog-home"),
    path("search/", GlobalSearchView.as_view(), name="catalog-search"),
    path("shop/search/", GlobalSearchView.as_view(), name="shop-search"),
    path("upcoming-stock/", UpcomingStockListView.as_view(), name="upcoming-stock"),
    path("notify-me/", NotifyMeView.as_view(), name="notify-me"),
    path("cms/<slug:slug>/", CMSPageDetailView.as_view(), name="cms-page"),
    path("shop-info/", ShopInfoView.as_view(), name="shop-info"),
    path("shop-enquiry/", ShopEnquiryView.as_view(), name="shop-enquiry"),
    path("admin/shop-enquiries/", ShopEnquiryListView.as_view(), name="admin-shop-enquiries"),
    path("admin/shop-settings/", ShopSettingsAdminView.as_view(), name="admin-shop-settings"),
    path("admin/fetch-images/", AdminFetchCatalogImagesView.as_view(), name="admin-fetch-images"),
    path("admin/images/retry/", AdminFetchCatalogImagesView.as_view(), name="admin-images-retry"),
    path("admin/images/issues/", AdminImageIssuesView.as_view(), name="admin-images-issues"),
    path("admin/seed-catalog/", AdminSeedCatalogView.as_view(), name="admin-seed-catalog"),
    path("", include(router.urls)),
]
