"""Load full Indian 2-wheeler catalog (23 brands, 223 models, 10 categories, 142 sub-categories) & real images."""
from django.core.management.base import BaseCommand

from apps.catalog.services.catalog_seeder import seed_indian_catalog


class Command(BaseCommand):
    help = "Idempotently seed 23 brands, 223 bike models (with segments), 10 categories, 142 sub-categories, and starter parts."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--images",
            action="store_true",
            default=False,
            help="Fetch real photography from Wikimedia Commons / Pexels / Unsplash and convert to WebP.",
        )

    def handle(self, *args, **options) -> None:
        self.stdout.write("Loading Arul Jothi Indian Bike Catalog...")
        stats = seed_indian_catalog(fetch_images=bool(options.get("images", False)))
        self.stdout.write(
            self.style.SUCCESS(
                f"Arul Jothi catalog loaded! Brands: {stats['brands']}, Models: {stats['models']}, "
                f"Categories: {stats['categories']}, Sub-categories: {stats['subcategories']}, "
                f"Parts: {stats['parts_total']}, Images OK: {stats['brands_ok'] + stats['models_ok'] + stats['categories_ok'] + stats['parts_ok']} "
                f"(Fallbacks: {stats['fallback_count']})"
            )
        )
