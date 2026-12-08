"""Management command to idempotently seed metadata and SKU data from CSV files."""

import csv
import logging
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from catalog.models import Category, Department, Location, SKU, SubCategory
from catalog.services import TaxonomyResolver, clean_text

logger = logging.getLogger("catalog.seed")


class Command(BaseCommand):
    """Idempotently seed metadata hierarchy and SKU rows from CSV files."""

    help = "Idempotently seed metadata hierarchy and SKU rows from CSV files."

    def add_arguments(self, parser):
        """Register CLI options for custom metadata and SKU CSV file paths."""
        parser.add_argument(
            "--metadata-file",
            type=Path,
            default=settings.BASE_DIR / "data" / "metadata.csv",
            help="Path to metadata CSV file.",
        )
        parser.add_argument(
            "--sku-file",
            type=Path,
            default=settings.BASE_DIR / "data" / "sku_data.csv",
            help="Path to SKU CSV file.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        """Execute metadata and SKU seeding inside a single atomic transaction."""
        metadata_path: Path = options["metadata_file"]
        sku_path: Path = options["sku_file"]

        meta_counts = self._seed_metadata(metadata_path)
        sku_counts = self._seed_skus(sku_path)

        summary = (
            "Seed complete — "
            f"Locations: {meta_counts['locations']}, "
            f"Departments: {meta_counts['departments']}, "
            f"Categories: {meta_counts['categories']}, "
            f"SubCategories: {meta_counts['subcategories']} | "
            f"SKUs: {sku_counts['total']} "
            f"(MATCHED={sku_counts['MATCHED']}, "
            f"NORMALIZED={sku_counts['NORMALIZED']}, "
            f"UNMAPPED={sku_counts['UNMAPPED']})"
        )
        logger.info(summary)
        self.stdout.write(self.style.SUCCESS(summary))

    def _seed_metadata(self, path: Path) -> dict[str, int]:
        """Seed the 4-level metadata taxonomy from CSV without duplicating existing nodes."""
        counts = {"locations": 0, "departments": 0, "categories": 0, "subcategories": 0}
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                loc_name = clean_text(row["Location"])
                dept_name = clean_text(row["Department"])
                cat_name = clean_text(row["Category"])
                subcat_name = clean_text(row["SubCategory"])

                loc = Location.objects.filter(name__iexact=loc_name).first()
                if loc is None:
                    loc = Location.objects.create(
                        name=loc_name, description=f"{loc_name} store area"
                    )
                    counts["locations"] += 1

                dept = Department.objects.filter(
                    location=loc, name__iexact=dept_name
                ).first()
                if dept is None:
                    dept = Department.objects.create(
                        location=loc,
                        name=dept_name,
                        description=f"{dept_name} department in {loc.name}",
                    )
                    counts["departments"] += 1

                cat = Category.objects.filter(
                    department=dept, name__iexact=cat_name
                ).first()
                if cat is None:
                    cat = Category.objects.create(
                        department=dept,
                        name=cat_name,
                        description=f"{cat_name} category under {dept.name}",
                    )
                    counts["categories"] += 1

                subcat = SubCategory.objects.filter(
                    category=cat, name__iexact=subcat_name
                ).first()
                if subcat is None:
                    SubCategory.objects.create(
                        category=cat,
                        name=subcat_name,
                        description=f"{subcat_name} subcategory under {cat.name}",
                    )
                    counts["subcategories"] += 1

        return counts

    def _seed_skus(self, path: Path) -> dict[str, int]:
        """Seed SKUs from CSV, resolving taxonomy links and preserving unmapped feed values."""
        counts = {
            "total": 0,
            SKU.MappingStatus.MATCHED: 0,
            SKU.MappingStatus.NORMALIZED: 0,
            SKU.MappingStatus.UNMAPPED: 0,
        }
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                sku_id = int(clean_text(row["SKU"]))
                sku_name = clean_text(row["NAME"])
                res = TaxonomyResolver.resolve(
                    location=row["LOCATION"],
                    department=row["DEPARTMENT"],
                    category=row["CATEGORY"],
                    subcategory=row["SUBCATEGORY"],
                )
                SKU.objects.update_or_create(
                    sku=sku_id,
                    defaults={
                        "name": sku_name,
                        "subcategory": res.subcategory,
                        "raw_location": res.raw_location,
                        "raw_department": res.raw_department,
                        "raw_category": res.raw_category,
                        "raw_subcategory": res.raw_subcategory,
                        "mapping_status": res.mapping_status,
                        "mapping_note": res.mapping_note,
                    },
                )
                counts["total"] += 1
                counts[res.mapping_status] += 1

        return counts
