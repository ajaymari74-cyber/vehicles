"""Read-only management command to audit duplicate Brands, Models, Categories & Sub-categories."""
import json

from django.core.management.base import BaseCommand

from apps.catalog.services.catalog_dedupe import audit_catalog_duplicates


class Command(BaseCommand):
    help = "Read-only audit listing duplicate Brands, Bike Models, Categories, and Sub-categories."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--json",
            action="store_true",
            default=False,
            help="Print full structured JSON output.",
        )

    def handle(self, *args, **options) -> None:
        report = audit_catalog_duplicates()
        if options.get("json"):
            self.stdout.write(json.dumps(report, indent=2))
            return

        t = report["totals"]
        self.stdout.write("=== ARUL JOTHI CATALOG DUPLICATE AUDIT (READ-ONLY) ===")
        self.stdout.write(
            f"Duplicate Brands: {t['brand_groups']} groups ({t['brand_extra_rows']} extra rows)"
        )
        for grp in report["duplicate_brands"]:
            rec_str = ", ".join(
                f"#{r['id']} '{r['name']}' [slug={r['slug']}, type={r['vehicle_type']}, logo={r['has_logo']}, models={r['models_count']}]"
                for r in grp["records"]
            )
            self.stdout.write(
                f"  - [{grp['normalized_key']}] canonical=#{grp['canonical_id']} '{grp['canonical_name']}' <- {rec_str}"
            )

        self.stdout.write(
            f"Duplicate Models: {t['model_groups']} groups ({t['model_extra_rows']} extra rows)"
        )
        for grp in report["duplicate_models"][:30]:
            rec_str = ", ".join(
                f"#{r['id']} '{r['name']}' (brand=#{r['brand_id']} {r['brand_name']}, img={r['has_image']}, parts={r['compatible_parts_count']})"
                for r in grp["records"]
            )
            self.stdout.write(
                f"  - [{grp['brand_key']} / {grp['model_key']}] canonical=#{grp['canonical_id']} <- {rec_str}"
            )
        if len(report["duplicate_models"]) > 30:
            self.stdout.write(f"  ... ({len(report['duplicate_models']) - 30} more duplicate model groups)")

        self.stdout.write(
            f"Duplicate Categories: {t['category_groups']} groups ({t['category_extra_rows']} extra rows)"
        )
        for grp in report["duplicate_categories"]:
            rec_str = ", ".join(
                f"#{r['id']} '{r['name']}' [slug={r['slug']}, parts={r['parts_count']}, subs={r['subcategories_count']}]"
                for r in grp["records"]
            )
            self.stdout.write(
                f"  - [{grp['normalized_key']}] canonical=#{grp['canonical_id']} <- {rec_str}"
            )

        self.stdout.write(
            f"Duplicate Sub-categories: {t['subcategory_groups']} groups ({t['subcategory_extra_rows']} extra rows)"
        )
        for grp in report["duplicate_subcategories"][:30]:
            rec_str = ", ".join(
                f"#{r['id']} '{r['name']}' [parent=#{r['parent_id']} {r['parent_name']}, parts={r['parts_count']}]"
                for r in grp["records"]
            )
            self.stdout.write(
                f"  - [{grp['parent_key']} / {grp['sub_key']}] canonical=#{grp['canonical_id']} <- {rec_str}"
            )
        if len(report["duplicate_subcategories"]) > 30:
            self.stdout.write(f"  ... ({len(report['duplicate_subcategories']) - 30} more sub-category groups)")
