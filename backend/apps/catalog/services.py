"""Catalog services for atomic part creation, compatibility sync, and validated image uploads."""
from pathlib import Path

from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.models import Part, PartCompatibility, PartImage, VehicleVariant

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def create_or_update_part(
    *,
    validated_data: dict,
    actor=None,
    instance: Part | None = None,
) -> Part:
    """Create or update a part and synchronize its compatible vehicle variants."""
    variant_ids = validated_data.pop("compatible_variant_ids", None)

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
        else:
            for attr, val in validated_data.items():
                setattr(instance, attr, val)
            instance.save()
            part = instance

        if variant_ids is not None:
            variants = list(VehicleVariant.objects.filter(id__in=variant_ids))
            PartCompatibility.objects.filter(part=part).delete()
            PartCompatibility.objects.bulk_create(
                [PartCompatibility(part=part, variant=v) for v in variants]
            )

    return part


def upload_part_image(*, part: Part, file_obj, is_primary: bool = False) -> PartImage:
    """Validate size/type and store part image via Cloudinary or configured storage."""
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

        cloud_name = settings.CLOUDINARY_STORAGE.get("CLOUD_NAME")
        if cloud_name and settings.CLOUDINARY_STORAGE.get("API_KEY"):
            import cloudinary.uploader

            result = cloudinary.uploader.upload(
                file_obj,
                folder=f"motospare/parts/{part.sku}",
                resource_type="image",
            )
            return PartImage.objects.create(
                part=part,
                image_url=result["secure_url"],
                is_primary=is_primary,
                sort_order=part.images.count(),
            )

        return PartImage.objects.create(
            part=part,
            image=file_obj,
            is_primary=is_primary,
            sort_order=part.images.count(),
        )
