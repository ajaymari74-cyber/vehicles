"""Notification persistence, WebSocket dispatch, and FCM push helper."""
import json
import logging

from django.conf import settings

from apps.accounts.models import User, UserRole
from apps.notifications.models import Notification

logger = logging.getLogger(__name__)
_firebase_app = None


def _get_firebase_app():
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    creds_json = getattr(settings, "FIREBASE_CREDENTIALS_JSON", "")
    creds_path = getattr(settings, "FIREBASE_CREDENTIALS_PATH", "")
    if not creds_json and not creds_path:
        return None

    try:
        import firebase_admin
        from firebase_admin import credentials

        if firebase_admin._apps:
            _firebase_app = firebase_admin.get_app()
            return _firebase_app

        if creds_json:
            cred = credentials.Certificate(json.loads(creds_json))
        else:
            cred = credentials.Certificate(creds_path)
        _firebase_app = firebase_admin.initialize_app(cred)
        return _firebase_app
    except Exception as exc:
        logger.warning("Firebase init skipped: %s", exc)
        return None


def send_fcm_push(*, user: User, title: str, body: str, data: dict | None = None) -> None:
    if not user.fcm_token:
        return
    app = _get_firebase_app()
    if app is None:
        return
    try:
        from firebase_admin import messaging

        str_data = {str(k): str(v) for k, v in (data or {}).items()}
        msg = messaging.Message(
            notification=messaging.Notification(title=title, body=body),
            data=str_data,
            token=user.fcm_token,
        )
        messaging.send(msg)
    except Exception as exc:
        logger.warning("FCM send failed for user %s: %s", user.id, exc)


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
    send_fcm_push(user=user, title=title, body=body, data={"type": notif_type, **(data or {})})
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
