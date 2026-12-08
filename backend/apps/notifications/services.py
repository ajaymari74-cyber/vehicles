"""Notification persistence and real-time WebSocket dispatch."""
from apps.accounts.models import User, UserRole
from apps.notifications.models import Notification


def create_and_dispatch_notification(
    *,
    user: User,
    notif_type: str,
    title: str,
    body: str,
    data: dict | None = None,
) -> Notification:
    notif = Notification.objects.create(
        user=user,
        type=notif_type,
        title=title,
        body=body,
        data=data or {},
    )
    try:
        from apps.realtime.services import broadcast_notification

        broadcast_notification(notif)
    except Exception:
        pass
    return notif


def notify_shop_admins(*, notif_type: str, title: str, body: str, data: dict | None = None) -> None:
    admins = User.objects.filter(role__in=[UserRole.SHOPKEEPER, UserRole.STAFF], is_active=True)
    for admin_user in admins:
        create_and_dispatch_notification(
            user=admin_user,
            notif_type=notif_type,
            title=title,
            body=body,
            data=data,
        )
