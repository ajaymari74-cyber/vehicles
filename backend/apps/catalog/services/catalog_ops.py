"""Catalog operations: part creation, compatibility sync, location moves, and image uploads."""
from pathlib import Path

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.models import (
    AuditLog,
    LocationHistory,
    Part,
    PartCompatibility,
    PartImage,
    VehicleModel,
    VehicleVariant,
)

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def record_audit_log(
    *,
    actor,
    action: str,
    entity: str,
    entity_id: object = "",
    before: dict | None = None,
    after: dict | None = None,
) -> AuditLog:
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        entity=entity,
        entity_id=str(entity_id or ""),
        before=before or {},
        after=after or {},
    )


def create_or_update_part(
    *,
    validated_data: dict,
    actor=None,
    instance: Part | None = None,
) -> Part:
    """Create or update a part and synchronize compatible vehicle models/variants."""
    variant_ids = validated_data.pop("compatible_variant_ids", None)
    model_ids = validated_data.pop("compatible_model_ids", None)

    before_snapshot: dict = {}
    if instance is not None:
        before_snapshot = {
            "price": str(instance.price),
            "cost_price": str(instance.cost_price),
            "stock": instance.stock,
            "availability": instance.availability,
            "shelf_no": instance.shelf_no,
            "rack_no": instance.rack_no,
            "bin_no": instance.bin_no,
        }

    with transaction.atomic():
        if instance is None:
            part = Part.objects.create(**validated_data)
            if part.stock > 0:
                from apps.inventory.models import StockMovement, StockMovementReason

                StockMovement.objects.create(
                    part=part,
                    qty_change=part.stock,
                    stock_before=0,
                    stock_after=part.stock,
                    reason=StockMovementReason.ADJUSTMENT,
                    reference_id=f"INIT-{part.sku}",
                    note="Initial opening stock",
                    actor=actor,
                )
            record_audit_log(
                actor=actor,
                action="part.create",
                entity="Part",
                entity_id=part.id,
                after={"sku": part.sku, "name": part.name, "price": str(part.price)},
            )
        else:
            old_loc = (instance.shelf_no, instance.rack_no, instance.bin_no)
            for attr, val in validated_data.items():
                setattr(instance, attr, val)
            instance.save()
            part = instance
            new_loc = (part.shelf_no, part.rack_no, part.bin_no)
            if old_loc != new_loc:
                LocationHistory.objects.create(
                    part=part,
                    old_shelf=old_loc[0],
                    old_rack=old_loc[1],
                    old_bin=old_loc[2],
                    new_shelf=new_loc[0],
                    new_rack=new_loc[1],
                    new_bin=new_loc[2],
                    changed_by=actor,
                    note="Updated via part edit",
                )
            record_audit_log(
                actor=actor,
                action="part.update",
                entity="Part",
                entity_id=part.id,
                before=before_snapshot,
                after={
                    "price": str(part.price),
                    "cost_price": str(part.cost_price),
                    "stock": part.stock,
                    "availability": part.availability,
                    "shelf_no": part.shelf_no,
                    "rack_no": part.rack_no,
                    "bin_no": part.bin_no,
                },
            )

        if variant_ids is not None:
            variants = list(VehicleVariant.objects.filter(id__in=variant_ids))
            PartCompatibility.objects.filter(part=part).delete()
            PartCompatibility.objects.bulk_create(
                [PartCompatibility(part=part, variant=v) for v in variants]
            )
            if model_ids is None:
                part.compatible_models.set({v.model_id for v in variants})

        if model_ids is not None:
            models = list(VehicleModel.objects.filter(id__in=model_ids))
            part.compatible_models.set(models)
            if variant_ids is None:
                variants = list(VehicleVariant.objects.filter(model_id__in=model_ids))
                PartCompatibility.objects.filter(part=part).delete()
                PartCompatibility.objects.bulk_create(
                    [PartCompatibility(part=part, variant=v) for v in variants],
                    ignore_conflicts=True,
                )

    return part


def move_part_location(
    *,
    part: Part,
    shelf_no: str,
    rack_no: str,
    bin_no: str = "",
    note: str = "",
    actor=None,
) -> Part:
    """Update part Shelf/Rack/Bin and append immutable LocationHistory + AuditLog."""
    with transaction.atomic():
        locked = Part.objects.select_for_update().get(pk=part.pk)
        old_shelf, old_rack, old_bin = locked.shelf_no, locked.rack_no, locked.bin_no
        locked.shelf_no = shelf_no.strip().upper()
        locked.rack_no = rack_no.strip().upper()
        locked.bin_no = bin_no.strip().upper()
        locked.save(update_fields=["shelf_no", "rack_no", "bin_no", "updated_at"])

        LocationHistory.objects.create(
            part=locked,
            old_shelf=old_shelf,
            old_rack=old_rack,
            old_bin=old_bin,
            new_shelf=locked.shelf_no,
            new_rack=locked.rack_no,
            new_bin=locked.bin_no,
            changed_by=actor if getattr(actor, "is_authenticated", False) else None,
            note=note,
        )
        record_audit_log(
            actor=actor,
            action="part.move_location",
            entity="Part",
            entity_id=locked.id,
            before={"shelf_no": old_shelf, "rack_no": old_rack, "bin_no": old_bin},
            after={
                "shelf_no": locked.shelf_no,
                "rack_no": locked.rack_no,
                "bin_no": locked.bin_no,
            },
        )
    return locked


def upload_part_image(*, part: Part, file_obj, is_primary: bool = False) -> PartImage:
    """Validate size/type and store part image in Django MEDIA_ROOT."""
    if file_obj is None:
        raise ValidationError({"image": "Image file is required."})

    if file_obj.size > MAX_IMAGE_BYTES:
        raise ValidationError({"image": "Image size must not exceed 5 MB."})

    ext = Path(file_obj.name).suffix.lower()
    content_type = getattr(file_obj, "content_type", "")
    if ext not in ALLOWED_IMAGE_EXTENSIONS or (
        content_type and content_type not in ALLOWED_IMAGE_CONTENT_TYPES
    ):
        raise ValidationError({"image": "Only JPG, PNG, and WEBP images are supported."})

    with transaction.atomic():
        if is_primary:
            PartImage.objects.filter(part=part, is_primary=True).update(is_primary=False)
        elif not PartImage.objects.filter(part=part).exists():
            is_primary = True

        img = PartImage.objects.create(
            part=part,
            image=file_obj,
            image_status="ok",
            image_credit="Uploaded by Arul Jothi Shop",
            is_primary=is_primary,
            sort_order=part.images.count(),
        )
        part.image_status = "ok"
        part.save(update_fields=["image_status", "updated_at"])
        return img
