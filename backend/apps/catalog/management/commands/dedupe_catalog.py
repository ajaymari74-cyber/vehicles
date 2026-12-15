"""Management command to safely merge duplicate Brands, Models, Categories, and Sub-categories."""
import json

from django.core.management.base import BaseCommand

from apps.catalog.services.catalog_dedupe import dedupe_catalog


class Command(BaseCommand):
    help = "Merge duplicate Brands, Bike Models, Categories & Sub-categories, re-pointing all FKs cleanly."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Simulate merges inside a rolled-back transaction without modifying the DB.",
        )

    def handle(self, *args, **options) -> None:
        dry_run = bool(options.get("dry_run", False))
        mode = "DRY-RUN (NO DB CHANGES)" if dry_run else "APPLY LIVE MERGE"
        self.stdout.write(f"=== DEDUPE CATALOG [{mode}] ===")
        summary = dedupe_catalog(dry_run=dry_run)
        self.stdout.write(json.dumps(summary, indent=2))
