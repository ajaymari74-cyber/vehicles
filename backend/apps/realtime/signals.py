"""Django signals broadcasting post-commit realtime events."""
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.catalog.models import Part


@receiver(pre_save, sender=Part)
def _capture_previous_part_price(sender, instance: Part, **kwargs) -> None:
    if instance.pk:
        old = Part.objects.filter(pk=instance.pk).values("price").first()
        instance._previous_price = old["price"] if old else None
    else:
        instance._previous_price = None


@receiver(post_save, sender=Part)
def _broadcast_part_price_update(sender, instance: Part, created: bool, **kwargs) -> None:
    if created:
        return
    prev = getattr(instance, "_previous_price", None)
    if prev is not None and prev != instance.price:
        old_str = str(prev)
        new_str = str(instance.price)
        transaction.on_commit(
            lambda: _safe_price_broadcast(instance.id, old_str, new_str)
        )


def _safe_price_broadcast(part_id: int, old_price: str, new_price: str) -> None:
    try:
        from apps.realtime.services import broadcast_price_change

        broadcast_price_change(part_id=part_id, old_price=old_price, new_price=new_price)
    except Exception:
        pass
