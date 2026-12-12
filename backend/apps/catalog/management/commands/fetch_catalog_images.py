"""Single-click catalog image sync command for brands, bike models, banners, and spare parts."""
from django.core.management.base import BaseCommand

from apps.catalog.management.commands._image_gen import (
    ensure_banner_image_file,
    ensure_brand_logo_file,
    ensure_part_image_file,
    ensure_vehicle_image_file,
)
from apps.catalog.models import Banner, Brand, Part, PartImage, VehicleModel


def sync_all_catalog_images() -> dict[str, int]:
    """Ensure every database record has a crisp local image stored under MEDIA_ROOT."""
    brand_count = 0
    for b in Brand.objects.all():
        rel = ensure_brand_logo_file(slug=b.slug, brand_name=b.name)
        if b.logo_url != rel:
            b.logo_url = rel
            b.save(update_fields=["logo_url"])
        brand_count += 1

    model_count = 0
    for m in VehicleModel.objects.select_related("brand").all():
        rel = ensure_vehicle_image_file(
            slug=f"{m.brand.slug}-{m.slug}",
            brand_name=m.brand.name,
            model_name=m.name,
        )
        if m.image_url != rel:
            m.image_url = rel
            m.save(update_fields=["image_url"])
        model_count += 1

    part_count = 0
    for p in Part.objects.select_related("category", "category__parent").all():
        top_cat = p.category.parent.name if p.category.parent else p.category.name
        rel = ensure_part_image_file(
            sku=p.sku,
            name=p.name,
            category_name=top_cat,
            brand_name=p.brand_name,
        )
        PartImage.objects.update_or_create(
            part=p,
            is_primary=True,
            defaults={"image_url": rel, "sort_order": 0},
        )
        part_count += 1

    banner_count = 0
    for b in Banner.objects.all():
        rel = ensure_banner_image_file(
            slug=f"banner-{b.id}",
            title=b.title,
            subtitle=b.subtitle,
        )
        if b.image_url != rel:
            b.image_url = rel
            b.save(update_fields=["image_url"])
        banner_count += 1

    return {
        "brands": brand_count,
        "models": model_count,
        "parts": part_count,
        "banners": banner_count,
    }


class Command(BaseCommand):
    help = "Generate or refresh all brand, bike model, banner, and spare part images in backend/media/."

    def handle(self, *args, **options) -> None:
        counts = sync_all_catalog_images()
        self.stdout.write(self.style.SUCCESS(f"Synced catalog images: {counts}"))
