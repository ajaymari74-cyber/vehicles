"""Reports & analytics API views for shopkeeper dashboard and exports."""
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal

from django.core.cache import cache
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import CustomerProfile, User, UserRole
from apps.catalog.models import (
    Banner,
    Brand,
    Coupon,
    Part,
    PartRequest,
    UpcomingStock,
    UpcomingStockStatus,
    VehicleModel,
)
from apps.catalog.serializers import PartListSerializer
from apps.core.permissions import IsShopkeeper, IsShopkeeperOrStaff
from apps.inventory.models import PurchaseOrder, PurchaseOrderStatus
from apps.orders.models import Order, OrderItem, OrderSource, OrderStatus


def _resolve_period(range_key: str, start_raw: str = "", end_raw: str = ""):
    now = timezone.now()
    tz = timezone.get_current_timezone()
    if range_key == "week":
        cur_start = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
        cur_end = now
    elif range_key == "month":
        cur_start = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
        cur_end = now
    elif range_key == "this_month":
        cur_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        cur_end = now
    elif range_key == "custom" and start_raw and end_raw:
        try:
            s_date = datetime.strptime(start_raw[:10], "%Y-%m-%d").date()
            e_date = datetime.strptime(end_raw[:10], "%Y-%m-%d").date()
            if e_date < s_date:
                s_date, e_date = e_date, s_date
            cur_start = timezone.make_aware(datetime.combine(s_date, time.min), tz)
            cur_end = timezone.make_aware(datetime.combine(e_date, time.max), tz)
        except ValueError:
            cur_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            cur_end = now
    else:
        range_key = "today"
        cur_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        cur_end = now

    span = max(cur_end - cur_start, timedelta(days=1))
    prev_end = cur_start
    prev_start = prev_end - span
    return range_key, cur_start, cur_end, prev_start, prev_end


def _pct_change(cur: Decimal, prev: Decimal) -> float:
    if prev == 0:
        return 100.0 if cur > 0 else 0.0
    return round(float(((cur - prev) / abs(prev)) * Decimal("100")), 1)


class AdminDashboardAnalyticsView(APIView):
    """Comprehensive read-only business control panel summary for Admin (role=shopkeeper)."""

    permission_classes = [IsShopkeeper]

    @extend_schema(summary="Admin control-panel analytics, profit, offers & ops", tags=["Reports"])
    def get(self, request) -> Response:
        range_param = (request.query_params.get("range") or "today").strip()
        start_raw = (request.query_params.get("start") or "").strip()
        end_raw = (request.query_params.get("end") or "").strip()
        range_key, cur_start, cur_end, prev_start, prev_end = _resolve_period(
            range_param, start_raw, end_raw
        )

        fresh = str(request.query_params.get("fresh", "")).lower() in ("1", "true", "yes")
        cache_key = f"reports:dashboard:{range_key}:{start_raw}:{end_raw}"
        if not fresh:
            cached = cache.get(cache_key)
            if cached is not None:
                return Response(cached)

        excluded_statuses = [OrderStatus.CANCELLED, OrderStatus.RETURNED]
        dec_field = DecimalField(max_digits=14, decimal_places=2)

        cur_orders_all = Order.objects.filter(created_at__gte=cur_start, created_at__lte=cur_end)
        cur_active_orders = cur_orders_all.exclude(status__in=excluded_statuses)
        prev_active_orders = Order.objects.filter(
            created_at__gte=prev_start,
            created_at__lt=prev_end,
        ).exclude(status__in=excluded_statuses)

        # Period Order KPIs (DB aggregation)
        cur_order_agg = cur_active_orders.aggregate(
            total_sales=Coalesce(Sum("total_amount"), Decimal("0.00")),
            total_discount=Coalesce(Sum("discount_amount"), Decimal("0.00")),
            orders_count=Count("id"),
            pos_sales=Coalesce(Sum("total_amount", filter=Q(source=OrderSource.POS)), Decimal("0.00")),
            pos_orders=Count("id", filter=Q(source=OrderSource.POS)),
            online_sales=Coalesce(Sum("total_amount", filter=Q(source=OrderSource.APP)), Decimal("0.00")),
            online_orders=Count("id", filter=Q(source=OrderSource.APP)),
        )
        prev_order_agg = prev_active_orders.aggregate(
            total_sales=Coalesce(Sum("total_amount"), Decimal("0.00")),
            orders_count=Count("id"),
        )

        # Status breakdown in period
        status_rows = cur_orders_all.values("status").annotate(cnt=Count("id"))
        by_status = {s: 0 for s, _ in OrderStatus.choices}
        for row in status_rows:
            by_status[row["status"]] = row["cnt"]
        pending_count = (
            by_status.get(OrderStatus.PLACED, 0)
            + by_status.get(OrderStatus.CONFIRMED, 0)
            + by_status.get(OrderStatus.PACKED, 0)
        )

        # COGS from stored cost_price_snapshot on OrderItem (DB aggregation)
        cost_expr = ExpressionWrapper(F("cost_price_snapshot") * F("quantity"), output_field=dec_field)
        gross_item_expr = ExpressionWrapper(F("unit_price") * F("quantity"), output_field=dec_field)
        profit_expr = ExpressionWrapper(
            (F("unit_price") - F("cost_price_snapshot")) * F("quantity"),
            output_field=dec_field,
        )

        cur_items = OrderItem.objects.filter(
            order__created_at__gte=cur_start,
            order__created_at__lte=cur_end,
        ).exclude(order__status__in=excluded_statuses)
        prev_items = OrderItem.objects.filter(
            order__created_at__gte=prev_start,
            order__created_at__lt=prev_end,
        ).exclude(order__status__in=excluded_statuses)

        cur_cost = cur_items.aggregate(total_cost=Coalesce(Sum(cost_expr), Decimal("0.00")))["total_cost"]
        prev_cost = prev_items.aggregate(total_cost=Coalesce(Sum(cost_expr), Decimal("0.00")))["total_cost"]

        cur_sales = cur_order_agg["total_sales"]
        prev_sales = prev_order_agg["total_sales"]
        cur_profit = cur_sales - cur_cost
        prev_profit = prev_sales - prev_cost
        margin_pct = (
            round(float((cur_profit / cur_sales) * Decimal("100")), 1)
            if cur_sales > 0
            else 0.0
        )

        # Inventory & Stock Valuation (DB aggregation)
        active_parts = Part.objects.filter(is_active=True)
        inv_agg = active_parts.aggregate(
            total_parts=Count("id"),
            total_units=Coalesce(Sum("stock"), 0),
            low_stock=Count("id", filter=Q(stock__lte=F("low_stock_threshold"), stock__gt=0)),
            out_of_stock=Count("id", filter=Q(stock__lte=0)),
            stock_val_buy=Coalesce(
                Sum(ExpressionWrapper(F("stock") * F("cost_price"), output_field=dec_field)),
                Decimal("0.00"),
            ),
            stock_val_sell=Coalesce(
                Sum(ExpressionWrapper(F("stock") * F("price"), output_field=dec_field)),
                Decimal("0.00"),
            ),
        )

        # Top 10 Most Profitable & Top Selling Parts
        top_profitable_rows = (
            cur_items.values("part_id", "part_name_snapshot", "sku_snapshot")
            .annotate(
                units_sold=Coalesce(Sum("quantity"), 0),
                revenue=Coalesce(Sum(gross_item_expr), Decimal("0.00")),
                total_cost=Coalesce(Sum(cost_expr), Decimal("0.00")),
                total_profit=Coalesce(Sum(profit_expr), Decimal("0.00")),
            )
            .order_by("-total_profit")[:10]
        )
        top_selling_rows = (
            cur_items.values("part_id", "part_name_snapshot", "sku_snapshot")
            .annotate(
                units_sold=Coalesce(Sum("quantity"), 0),
                revenue=Coalesce(Sum("line_total"), Decimal("0.00")),
                total_profit=Coalesce(Sum(profit_expr), Decimal("0.00")),
            )
            .order_by("-units_sold")[:10]
        )

        sold_part_ids = cur_items.values_list("part_id", flat=True).distinct()
        slow_moving_qs = (
            active_parts.filter(stock__gt=0)
            .exclude(id__in=sold_part_ids)
            .order_by("-stock", "last_sold_at")
            .values("id", "name", "sku", "stock", "price", "cost_price")[:10]
        )

        # Margin & Data Error Watchlists
        margin_expr = ExpressionWrapper(
            ((F("price") - F("cost_price")) * Decimal("100.00")) / F("price"),
            output_field=dec_field,
        )
        low_margin_qs = (
            active_parts.filter(cost_price__gt=0, price__gt=0)
            .annotate(calc_margin=margin_expr)
            .filter(Q(price__lt=F("cost_price")) | Q(calc_margin__lt=Decimal("10.00")))
            .order_by("calc_margin")
            .values("id", "name", "sku", "cost_price", "price", "mrp", "calc_margin")[:15]
        )
        mrp_error_qs = (
            active_parts.filter(mrp__gt=0, mrp__lt=F("price"))
            .order_by("name")
            .values("id", "name", "sku", "cost_price", "price", "mrp")[:15]
        )

        # Offers & Discounts
        total_discount = cur_order_agg["total_discount"]
        discount_impact_pct = (
            round(float((total_discount / (cur_profit + total_discount)) * Decimal("100")), 1)
            if (cur_profit + total_discount) > 0 and total_discount > 0
            else 0.0
        )
        coupon_discounts = {
            (r["coupon_code"] or "").upper(): r["disc"]
            for r in cur_active_orders.exclude(coupon_code="")
            .values("coupon_code")
            .annotate(disc=Coalesce(Sum("discount_amount"), Decimal("0.00")))
        }
        active_coupons = [
            {
                "id": c.id,
                "code": c.code,
                "discount_type": c.discount_type,
                "value": str(c.value),
                "used_count": c.used_count,
                "usage_limit": c.usage_limit,
                "expires_at": c.expires_at.isoformat() if c.expires_at else None,
                "discount_given": str(coupon_discounts.get(c.code.upper(), Decimal("0.00"))),
            }
            for c in Coupon.objects.filter(is_active=True).order_by("-used_count", "code")[:12]
        ]
        active_banners = [
            {
                "id": b.id,
                "title": b.title,
                "subtitle": b.subtitle,
                "link_type": b.link_type,
                "link_value": b.link_value,
            }
            for b in Banner.objects.filter(is_active=True).order_by("sort_order", "id")[:8]
        ]

        # Operations Lists
        recent_orders = [
            {
                "id": o.id,
                "order_number": o.order_number,
                "customer_name": o.customer_name or "Walk-in",
                "source": o.source,
                "status": o.status,
                "total_amount": str(o.total_amount),
                "whatsapp_status": getattr(getattr(o, "invoice", None), "whatsapp_status", "pending"),
                "created_at": o.created_at.isoformat(),
            }
            for o in Order.objects.select_related("invoice").order_by("-created_at")[:8]
        ]
        low_stock_list = list(
            active_parts.filter(stock__lte=F("low_stock_threshold"), stock__gt=0)
            .order_by("stock")
            .values("id", "name", "sku", "stock", "low_stock_threshold", "cost_price", "price")[:10]
        )
        out_of_stock_list = list(
            active_parts.filter(stock__lte=0)
            .order_by("name")
            .values("id", "name", "sku", "stock", "cost_price", "price")[:10]
        )
        upcoming_arrivals = [
            {
                "id": u.id,
                "part_id": u.part_id,
                "part_name": u.part.name,
                "sku": u.part.sku,
                "expected_qty": u.expected_qty,
                "expected_date": u.expected_date.isoformat(),
                "supplier_name": u.supplier_name,
            }
            for u in UpcomingStock.objects.select_related("part")
            .filter(status=UpcomingStockStatus.PENDING)
            .order_by("expected_date")[:8]
        ]
        open_pos = PurchaseOrder.objects.select_related("supplier").filter(
            status__in=[PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.ORDERED]
        )
        po_agg = open_pos.aggregate(
            count=Count("id"),
            total=Coalesce(Sum("total_amount"), Decimal("0.00")),
        )
        supplier_dues_items = [
            {
                "id": po.id,
                "po_number": po.po_number,
                "supplier_name": po.supplier.name,
                "status": po.status,
                "total_amount": str(po.total_amount),
                "created_at": po.created_at.isoformat(),
            }
            for po in open_pos.order_by("-created_at")[:6]
        ]
        missing_demand = [
            {
                "id": pr.id,
                "query_text": pr.query_text,
                "request_count": pr.request_count,
                "customer_phone": pr.customer_phone,
                "note": pr.note,
            }
            for pr in PartRequest.objects.filter(status="open").order_by("-request_count", "-created_at")[:8]
        ]

        # Charts (DB aggregated)
        series_start = min(cur_start, timezone.now() - timedelta(days=13))
        daily_orders = {
            r["day"]: r
            for r in Order.objects.exclude(status__in=excluded_statuses)
            .filter(created_at__gte=series_start, created_at__lte=cur_end)
            .annotate(day=TruncDate("created_at", tzinfo=dt_timezone.utc))
            .filter(day__isnull=False)
            .values("day")
            .annotate(revenue=Coalesce(Sum("total_amount"), Decimal("0.00")), orders=Count("id"))
            .order_by("day")
        }
        daily_costs = {
            r["day"]: r["cost"]
            for r in OrderItem.objects.exclude(order__status__in=excluded_statuses)
            .filter(order__created_at__gte=series_start, order__created_at__lte=cur_end)
            .annotate(day=TruncDate("order__created_at", tzinfo=dt_timezone.utc))
            .filter(day__isnull=False)
            .values("day")
            .annotate(cost=Coalesce(Sum(cost_expr), Decimal("0.00")))
        }
        daily_series = []
        for day_key in sorted(k for k in daily_orders.keys() if k is not None):
            rev_val = float(daily_orders[day_key]["revenue"])
            cost_val = float(daily_costs.get(day_key, Decimal("0.00")))
            daily_series.append(
                {
                    "date": day_key.isoformat(),
                    "revenue": round(rev_val, 2),
                    "cost": round(cost_val, 2),
                    "profit": round(rev_val - cost_val, 2),
                    "orders": daily_orders[day_key]["orders"],
                }
            )

        brand_rows = (
            cur_items.values("part__brand_name")
            .annotate(
                revenue=Coalesce(Sum("line_total"), Decimal("0.00")),
                cost=Coalesce(Sum(cost_expr), Decimal("0.00")),
                profit=Coalesce(Sum(profit_expr), Decimal("0.00")),
                quantity=Coalesce(Sum("quantity"), 0),
            )
            .order_by("-revenue")[:8]
        )
        cat_rows = (
            cur_items.values("part__category__name")
            .annotate(
                revenue=Coalesce(Sum("line_total"), Decimal("0.00")),
                cost=Coalesce(Sum(cost_expr), Decimal("0.00")),
                profit=Coalesce(Sum(profit_expr), Decimal("0.00")),
                quantity=Coalesce(Sum("quantity"), 0),
            )
            .order_by("-revenue")[:8]
        )

        payload = {
            "period": {
                "range": range_key,
                "start": cur_start.date().isoformat(),
                "end": cur_end.date().isoformat(),
            },
            "kpis": {
                "total_sales": str(cur_sales.quantize(Decimal("0.01"))),
                "sales_trend_pct": _pct_change(cur_sales, prev_sales),
                "total_purchase_cost": str(cur_cost.quantize(Decimal("0.01"))),
                "cost_trend_pct": _pct_change(cur_cost, prev_cost),
                "gross_profit": str(cur_profit.quantize(Decimal("0.01"))),
                "profit_trend_pct": _pct_change(cur_profit, prev_profit),
                "margin_percent": margin_pct,
                "orders_count": cur_order_agg["orders_count"],
                "orders_trend_pct": _pct_change(
                    Decimal(cur_order_agg["orders_count"]),
                    Decimal(prev_order_agg["orders_count"]),
                ),
                "pending_orders_count": pending_count,
                "orders_by_status": by_status,
                "walkin_sales": str(cur_order_agg["pos_sales"].quantize(Decimal("0.01"))),
                "walkin_orders": cur_order_agg["pos_orders"],
                "online_sales": str(cur_order_agg["online_sales"].quantize(Decimal("0.01"))),
                "online_orders": cur_order_agg["online_orders"],
                "stock_value_buy": str(inv_agg["stock_val_buy"].quantize(Decimal("0.01"))),
                "stock_value_sell": str(inv_agg["stock_val_sell"].quantize(Decimal("0.01"))),
                "total_stock_units": int(inv_agg["total_units"] or 0),
                "total_parts_count": inv_agg["total_parts"] or 0,
                "low_stock_count": inv_agg["low_stock"] or 0,
                "out_of_stock_count": inv_agg["out_of_stock"] or 0,
                "total_customers_count": CustomerProfile.objects.count(),
            },
            "profit_insights": {
                "top_profitable_parts": [
                    {
                        "part_id": r["part_id"],
                        "name": r["part_name_snapshot"],
                        "sku": r["sku_snapshot"],
                        "units_sold": r["units_sold"],
                        "profit_per_unit": str(
                            (r["total_profit"] / r["units_sold"]).quantize(Decimal("0.01"))
                            if r["units_sold"] > 0
                            else Decimal("0.00")
                        ),
                        "total_profit": str(r["total_profit"].quantize(Decimal("0.01"))),
                        "revenue": str(r["revenue"].quantize(Decimal("0.01"))),
                    }
                    for r in top_profitable_rows
                ],
                "top_selling_parts": [
                    {
                        "part_id": r["part_id"],
                        "name": r["part_name_snapshot"],
                        "sku": r["sku_snapshot"],
                        "units_sold": r["units_sold"],
                        "revenue": str(r["revenue"].quantize(Decimal("0.01"))),
                        "total_profit": str(r["total_profit"].quantize(Decimal("0.01"))),
                    }
                    for r in top_selling_rows
                ],
                "slow_moving_parts": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "sku": p["sku"],
                        "stock": p["stock"],
                        "price": str(p["price"]),
                        "cost_price": str(p["cost_price"]),
                    }
                    for p in slow_moving_qs
                ],
                "low_margin_or_loss_parts": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "sku": p["sku"],
                        "cost_price": str(p["cost_price"]),
                        "price": str(p["price"]),
                        "mrp": str(p["mrp"]),
                        "margin_percent": round(float(p["calc_margin"] or 0), 1),
                        "is_loss": p["price"] < p["cost_price"],
                    }
                    for p in low_margin_qs
                ],
                "mrp_error_parts": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "sku": p["sku"],
                        "cost_price": str(p["cost_price"]),
                        "price": str(p["price"]),
                        "mrp": str(p["mrp"]),
                    }
                    for p in mrp_error_qs
                ],
            },
            "offers_summary": {
                "total_discount_given": str(total_discount.quantize(Decimal("0.01"))),
                "discount_profit_impact_pct": discount_impact_pct,
                "active_coupons": active_coupons,
                "active_banners": active_banners,
            },
            "operations": {
                "recent_orders": recent_orders,
                "low_stock_alerts": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "sku": p["sku"],
                        "stock": p["stock"],
                        "low_stock_threshold": p["low_stock_threshold"],
                        "cost_price": str(p["cost_price"]),
                        "price": str(p["price"]),
                    }
                    for p in low_stock_list
                ],
                "out_of_stock_parts": [
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "sku": p["sku"],
                        "stock": p["stock"],
                        "cost_price": str(p["cost_price"]),
                        "price": str(p["price"]),
                    }
                    for p in out_of_stock_list
                ],
                "upcoming_arrivals": upcoming_arrivals,
                "supplier_dues": {
                    "open_count": po_agg["count"] or 0,
                    "total_amount": str(po_agg["total"].quantize(Decimal("0.01"))),
                    "items": supplier_dues_items,
                },
                "missing_demand": missing_demand,
            },
            "charts": {
                "daily_series": daily_series,
                "sales_by_brand": [
                    {
                        "brand": r["part__brand_name"] or "Unbranded",
                        "revenue": float(r["revenue"]),
                        "cost": float(r["cost"]),
                        "profit": float(r["profit"]),
                        "quantity": r["quantity"],
                    }
                    for r in brand_rows
                ],
                "sales_by_category": [
                    {
                        "category": r["part__category__name"] or "Uncategorized",
                        "revenue": float(r["revenue"]),
                        "cost": float(r["cost"]),
                        "profit": float(r["profit"]),
                        "quantity": r["quantity"],
                    }
                    for r in cat_rows
                ],
            },
        }
        cache.set(cache_key, payload, 60)
        return Response(payload)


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
            .annotate(day=TruncDate("created_at", tzinfo=dt_timezone.utc))
            .filter(day__isnull=False)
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
                if r["day"] is not None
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
