"""Seed complete Arul Jothi two-wheeler catalog, inventory, roles, banners, coupons, and images."""
from django.core.management.base import BaseCommand

from apps.catalog.services.catalog_seeder import seed_indian_catalog


class Command(BaseCommand):
    help = "Seed complete Arul Jothi two-wheeler spare parts & accessories database."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--images",
            action="store_true",
            default=False,
            help="Also fetch real remote photography (Wikimedia/Pexels/Unsplash).",
        )
        parser.add_argument(
            "--reset-cars",
            action="store_true",
            default=True,
            help="Retained for backwards CLI compatibility.",
        )

    def handle(self, *args, **options) -> None:
        self.stdout.write("Seeding Arul Jothi two-wheeler database...")
        stats = seed_indian_catalog(fetch_images=bool(options.get("images", False)))
        self.stdout.write(
            self.style.SUCCESS(
                f"Arul Jothi seed complete! Brands: {stats['brands']}, "
                f"Models: {stats['models']}, "
                f"Categories: {stats['categories']} + {stats['subcategories']} sub, "
                f"Parts: {stats['parts_total']}"
            )
        )
