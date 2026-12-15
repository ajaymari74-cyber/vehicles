# Generated manually with safe historical cost backfill.

from decimal import Decimal
from django.db import migrations, models


def _backfill_cost_snapshot(apps, schema_editor) -> None:
    OrderItem = apps.get_model("orders", "OrderItem")
    to_update = []
    for item in OrderItem.objects.select_related("part").filter(
        cost_price_snapshot=Decimal("0.00")
    ).iterator(chunk_size=500):
        part_cost = getattr(item.part, "cost_price", None) or Decimal("0.00")
        if part_cost > 0:
            item.cost_price_snapshot = part_cost
            to_update.append(item)
            if len(to_update) >= 500:
                OrderItem.objects.bulk_update(to_update, ["cost_price_snapshot"])
                to_update.clear()
    if to_update:
        OrderItem.objects.bulk_update(to_update, ["cost_price_snapshot"])


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0002_alter_cartitem_unique_together_cartitem_variant_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="orderitem",
            name="cost_price_snapshot",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0.00"),
                max_digits=12,
            ),
        ),
        migrations.RunPython(_backfill_cost_snapshot, migrations.RunPython.noop),
    ]
