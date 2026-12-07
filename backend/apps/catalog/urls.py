"""Catalog URLs."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.catalog.views import (
    BrandViewSet,
    PartCategoryViewSet,
    PartViewSet,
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

urlpatterns = [
    path("", include(router.urls)),
]
