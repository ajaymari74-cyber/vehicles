"""Channel layer broadcast helpers for stock, price, order, and notification events."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

from apps.catalog.models import Part
from apps.notifications.models import Notification
from apps.notifications.services import create_and_dispatch_notification, notify_shop_admins
from apps.orders.models import Order


def _send_to_groups(groups: list[str], event_type: str, data: dict) -> None:
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    payload = {
        "type": event_type,
        "data": data,
        "ts": timezone.now().isoformat(),
    }
    for grp in groups:
        async_to_sync(channel_layer.group_send)(
            grp,
            {"type": "broadcast.event", "payload": payload},
        )


def broadcast_stock_change(*, part_id: int) -> None:
    part = Part.objects.filter(pk=part_id).first()
    if part is None:
        return
    data = {
        "part_id": part.id,
        "sku": part.sku,
        "name": part.name,
        "stock": part.stock,
        "low_stock_threshold": part.low_stock_threshold,
        "is_low_stock": part.is_low_stock,
    }
    _send_to_groups(["catalog", f"part_{part.id}", "shop_admin"], "stock.updated", data)

    if part.is_low_stock:
        _send_to_groups(["shop_admin"], "stock.low", data)
        notify_shop_admins(
            notif_type="stock.low",
            title=f"Low Stock Alert: {part.name}",
            body=f"Only {part.stock} units left for {part.sku} (threshold {part.low_stock_threshold}).",
            data={"part_id": part.id, "stock": part.stock},
        )


def broadcast_price_change(*, part_id: int, old_price: str, new_price: str) -> None:
    part = Part.objects.filter(pk=part_id).first()
    if part is None:
        return
    _send_to_groups(
        ["catalog", f"part_{part.id}", "shop_admin"],
        "price.updated",
        {
            "part_id": part.id,
            "sku": part.sku,
            "name": part.name,
            "old_price": old_price,
            "new_price": new_price,
            "mrp": str(part.mrp),
        },
    )


def broadcast_order_created(*, order_id: int) -> None:
    order = Order.objects.filter(pk=order_id).first()
    if order is None:
        return
    data = {
        "order_id": order.id,
        "order_number": order.order_number,
        "source": order.source,
        "status": order.status,
        "customer_name": order.customer_name,
        "total_amount": str(order.total_amount),
    }
    groups = ["shop_admin"]
    if order.customer_id:
        groups.append(f"user_{order.customer_id}")
    _send_to_groups(groups, "order.created", data)

    if order.source == "app":
        notify_shop_admins(
            notif_type="order.created",
            title=f"New Order {order.order_number}",
            body=f"{order.customer_name} placed an order worth Rs.{order.total_amount}.",
            data={"order_id": order.id},
        )


def broadcast_order_status_changed(*, order_id: int) -> None:
    order = Order.objects.select_related("customer").filter(pk=order_id).first()
    if order is None:
        return
    data = {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "payment_status": order.payment_status,
    }
    groups = ["shop_admin"]
    if order.customer_id:
        groups.append(f"user_{order.customer_id}")
    _send_to_groups(groups, "order.status_changed", data)

    if order.customer:
        create_and_dispatch_notification(
            user=order.customer,
            notif_type="order.status_changed",
            title=f"Order {order.order_number}: {order.status.title()}",
            body=f"Your order status is now {order.status.upper()}.",
            data={"order_id": order.id, "status": order.status},
        )


def broadcast_notification(notification: Notification) -> None:
    _send_to_groups(
        [f"user_{notification.user_id}"],
        "notification.new",
        {
            "id": notification.id,
            "type": notification.type,
            "title": notification.title,
            "body": notification.body,
            "data": notification.data,
            "created_at": notification.created_at.isoformat(),
        },
    )
