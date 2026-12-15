"""Django-filter definitions for catalog parts."""
from django.db.models import F, Q
import django_filters

from apps.catalog.models import Part


class PartFilter(django_filters.FilterSet):
    vehicle_type = django_filters.NumberFilter(method="filter_vehicle_type")
    brand = django_filters.NumberFilter(method="filter_brand")
    model = django_filters.NumberFilter(method="filter_model")
    variant = django_filters.NumberFilter(
        field_name="compatible_variants__id",
        distinct=True,
    )
    category = django_filters.NumberFilter(method="filter_category")
    min_price = django_filters.NumberFilter(field_name="price", lookup_expr="gte")
    max_price = django_filters.NumberFilter(field_name="price", lookup_expr="lte")
    in_stock = django_filters.BooleanFilter(method="filter_in_stock")
    low_stock = django_filters.BooleanFilter(method="filter_low_stock")
    availability = django_filters.CharFilter(field_name="availability")
    shelf_no = django_filters.CharFilter(field_name="shelf_no", lookup_expr="icontains")
    rack_no = django_filters.CharFilter(field_name="rack_no", lookup_expr="icontains")
    is_featured = django_filters.BooleanFilter(field_name="is_featured")

    class Meta:
        model = Part
        fields = [
            "category",
            "availability",
            "is_featured",
            "vehicle_type",
            "brand",
            "model",
            "variant",
        ]

    def filter_vehicle_type(self, queryset, name: str, value: int):
        return queryset.filter(
            Q(compatible_models__brand__vehicle_type_id=value)
            | Q(compatible_variants__model__brand__vehicle_type_id=value)
        ).distinct()

    def filter_brand(self, queryset, name: str, value: int):
        return queryset.filter(
            Q(compatible_models__brand_id=value)
            | Q(compatible_variants__model__brand_id=value)
        ).distinct()

    def filter_model(self, queryset, name: str, value: int):
        return queryset.filter(
            Q(compatible_models__id=value)
            | Q(compatible_variants__model_id=value)
        ).distinct()

    def filter_category(self, queryset, name: str, value: int):
        return queryset.filter(Q(category_id=value) | Q(category__parent_id=value))

    def filter_in_stock(self, queryset, name: str, value: bool):
        if value is True:
            return queryset.filter(stock__gt=0)
        if value is False:
            return queryset.filter(stock=0)
        return queryset

    def filter_low_stock(self, queryset, name: str, value: bool):
        if value is True:
            return queryset.filter(stock__lte=F("low_stock_threshold"))
        return queryset
