"""Reports & analytics API views for shopkeeper dashboard and exports."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import CustomerProfile, User, UserRole
from apps.catalog.models import Brand, Part, VehicleModel
from apps.catalog.serializers import PartListSerializer
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrStaff
from apps.orders.models import Order, OrderItem, OrderStatus


def _range_start(range_param: str):
    now = timezone.now()
    if range_param == "today":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if range_param == "week":
        return now - timedelta(days=7)
    if range_param == "month":
        return now - timedelta(days=30)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


class ReportSummaryView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    @extend_schema(summary="Dashboard summary KPIs", tags=["Reports"])
    def get(self, request) -> Response:
        range_key = request.query_params.get("range", "today")
        since = _range_start(range_key)

        active_orders = Order.objects.exclude(
            status__in=[OrderStatus.CANCELLED, OrderStatus.RETURNED]
        ).filter(created_at__gte=since)

        agg = active_orders.aggregate(
            revenue=Sum("total_amount"),
            order_count=Count("id"),
        )
        my_agg = active_orders.filter(created_by=request.user).aggregate(
            revenue=Sum("total_amount"),
            order_count=Count("id"),
        )
        active_parts = Part.objects.filter(is_active=True)
        low_stock_count = active_parts.filter(stock__lte=F("low_stock_threshold")).count()
        out_of_stock_count = active_parts.filter(stock__lte=0).count()
        total_stock_units = active_parts.aggregate(total=Sum("stock"))["total"] or 0
        pending_orders = Order.objects.filter(
            status__in=[OrderStatus.PLACED, OrderStatus.CONFIRMED, OrderStatus.PACKED]
        ).count()

        return Response(
            {
                "range": range_key,
                "revenue": str(agg["revenue"] or Decimal("0.00")),
                "orders_count": agg["order_count"] or 0,
                "pending_orders_count": pending_orders,
                "low_stock_count": low_stock_count,
                "out_of_stock_count": out_of_stock_count,
                "total_parts_count": active_parts.count(),
                "total_brands_count": Brand.objects.filter(is_active=True).count(),
                "total_models_count": VehicleModel.objects.count(),
                "total_stock_units": int(total_stock_units),
                "total_customers_count": CustomerProfile.objects.count(),
                "my_orders_count": my_agg["order_count"] or 0,
                "my_revenue": str(my_agg["revenue"] or Decimal("0.00")),
            }
        )


class SalesSeriesView(APIView):
    permission_classes = [IsShopkeeper]

    @extend_schema(summary="Daily sales revenue series", tags=["Reports"])
    def get(self, request) -> Response:
        days = int(request.query_params.get("days", 14))
        days = max(1, min(days, 90))
        since = timezone.now() - timedelta(days=days)

        rows = (
            Order.objects.exclude(status__in=[OrderStatus.CANCELLED, OrderStatus.RETURNED])
            .filter(created_at__gte=since)
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(revenue=Sum("total_amount"), orders=Count("id"))
            .order_by("day")
        )
        return Response(
            [
                {
                    "date": r["day"].isoformat(),
                    "revenue": float(r["revenue"] or 0),
                    "orders": r["orders"],
                }
                for r in rows
            ]
        )


class TopPartsView(APIView):
    permission_classes = [IsShopkeeper]

    @extend_schema(summary="Top selling parts by revenue and quantity", tags=["Reports"])
    def get(self, request) -> Response:
        limit = int(request.query_params.get("limit", 10))
        rows = (
            OrderItem.objects.exclude(
                order__status__in=[OrderStatus.CANCELLED, OrderStatus.RETURNED]
            )
            .values("part_id", "part_name_snapshot", "sku_snapshot")
            .annotate(
                total_qty=Sum("quantity"),
                total_revenue=Sum("line_total"),
            )
            .order_by("-total_qty")[:limit]
        )
        return Response(
            [
                {
                    "part_id": r["part_id"],
                    "name": r["part_name_snapshot"],
                    "sku": r["sku_snapshot"],
                    "quantity_sold": r["total_qty"],
                    "revenue": str(r["total_revenue"] or Decimal("0.00")),
                }
                for r in rows
            ]
        )


class LowStockReportView(APIView):
    permission_classes = [IsShopkeeperOrStaff]

    @extend_schema(summary="List low-stock parts", tags=["Reports"])
    def get(self, request) -> Response:
        parts = (
            Part.objects.select_related("category")
            .prefetch_related("images")
            .filter(is_active=True, stock__lte=F("low_stock_threshold"))
            .order_by("stock")
        )
        return Response(PartListSerializer(parts, many=True).data)


class CategoryRevenueView(APIView):
    permission_classes = [IsShopkeeper]

    @extend_schema(summary="Revenue breakdown by part category", tags=["Reports"])
    def get(self, request) -> Response:
        rows = (
            OrderItem.objects.exclude(
                order__status__in=[OrderStatus.CANCELLED, OrderStatus.RETURNED]
            )
            .values("part__category__name")
            .annotate(revenue=Sum("line_total"), qty=Sum("quantity"))
            .order_by("-revenue")
        )
        return Response(
            [
                {
                    "category": r["part__category__name"] or "Uncategorized",
                    "revenue": float(r["revenue"] or 0),
                    "quantity": r["qty"] or 0,
                }
                for r in rows
            ]
        )


class StaffPerformanceView(APIView):
    permission_classes = [IsShopkeeper]

    @extend_schema(summary="Sales performance by staff / admin user", tags=["Reports"])
    def get(self, request) -> Response:
        staff_users = User.objects.filter(
            role__in=[UserRole.STAFF, UserRole.SHOPKEEPER]
        ).order_by("name")
        rows = (
            Order.objects.filter(created_by__in=staff_users)
            .exclude(status__in=[OrderStatus.CANCELLED, OrderStatus.RETURNED])
            .values("created_by_id")
            .annotate(orders_count=Count("id"), revenue=Sum("total_amount"))
        )
        stats_by_id = {r["created_by_id"]: r for r in rows}
        return Response(
            [
                {
                    "user_id": u.id,
                    "name": u.name,
                    "phone": u.phone,
                    "role": u.role,
                    "orders_count": stats_by_id.get(u.id, {}).get("orders_count", 0),
                    "revenue": str(
                        stats_by_id.get(u.id, {}).get("revenue") or Decimal("0.00")
                    ),
                }
                for u in staff_users
            ]
        )
