"""Domain services for metadata normalization, taxonomy resolution, and SKU querying."""

import logging
from dataclasses import dataclass
from typing import Optional

from django.db.models import Q, QuerySet

from catalog.models import Category, Department, Location, SKU, SubCategory

logger = logging.getLogger("catalog.services")

LOCATION_ALIASES: dict[str, str] = {
    "permiter": "Perimeter",
}


def clean_text(value: str) -> str:
    """Trim leading/trailing whitespace and collapse internal runs of spaces."""
    return " ".join((value or "").strip().split())


def normalize_location_name(name: str) -> tuple[str, bool]:
    """Return the canonical location name if a known alias applies, plus whether it changed."""
    cleaned = clean_text(name)
    canonical = LOCATION_ALIASES.get(cleaned.lower())
    if canonical:
        return canonical, canonical.lower() != cleaned.lower() or canonical != cleaned
    return cleaned, False


def _location_query_variants(name: str) -> list[str]:
    """Return canonical location name plus any known typo aliases that map to it."""
    canonical, _ = normalize_location_name(name)
    variants = {canonical}
    for alias, target in LOCATION_ALIASES.items():
        if target.lower() == canonical.lower():
            variants.add(alias)
    return list(variants)


@dataclass(frozen=True)
class ResolutionResult:
    """Outcome of resolving raw metadata strings against the canonical taxonomy."""

    subcategory: Optional[SubCategory]
    mapping_status: str
    mapping_note: str
    raw_location: str
    raw_department: str
    raw_category: str
    raw_subcategory: str


class TaxonomyResolver:
    """Resolve raw SKU metadata strings to a canonical SubCategory when possible."""

    @staticmethod
    def resolve(
        location: str,
        department: str,
        category: str,
        subcategory: str,
    ) -> ResolutionResult:
        """Walk Location -> Department -> Category -> SubCategory and return resolution state."""
        raw_loc = clean_text(location)
        raw_dept = clean_text(department)
        raw_cat = clean_text(category)
        raw_subcat = clean_text(subcategory)

        resolved_loc_name, loc_normalized = normalize_location_name(raw_loc)
        notes: list[str] = []
        if loc_normalized:
            notes.append(f"Normalized location '{raw_loc}' -> '{resolved_loc_name}'")

        loc_obj = Location.objects.filter(name__iexact=resolved_loc_name).first()
        if loc_obj is None:
            notes.append(f"Location '{resolved_loc_name}' not found in metadata")
            return ResolutionResult(
                subcategory=None,
                mapping_status=SKU.MappingStatus.UNMAPPED,
                mapping_note="; ".join(notes),
                raw_location=raw_loc,
                raw_department=raw_dept,
                raw_category=raw_cat,
                raw_subcategory=raw_subcat,
            )

        dept_obj = Department.objects.filter(
            location=loc_obj, name__iexact=raw_dept
        ).first()
        if dept_obj is None:
            notes.append(
                f"Department '{raw_dept}' not found under Location '{loc_obj.name}'"
            )
            return ResolutionResult(
                subcategory=None,
                mapping_status=SKU.MappingStatus.UNMAPPED,
                mapping_note="; ".join(notes),
                raw_location=raw_loc,
                raw_department=raw_dept,
                raw_category=raw_cat,
                raw_subcategory=raw_subcat,
            )

        cat_obj = Category.objects.filter(
            department=dept_obj, name__iexact=raw_cat
        ).first()
        if cat_obj is None:
            notes.append(
                f"Category '{raw_cat}' not found under Department '{dept_obj.name}'"
            )
            return ResolutionResult(
                subcategory=None,
                mapping_status=SKU.MappingStatus.UNMAPPED,
                mapping_note="; ".join(notes),
                raw_location=raw_loc,
                raw_department=raw_dept,
                raw_category=raw_cat,
                raw_subcategory=raw_subcat,
            )

        subcat_obj = SubCategory.objects.filter(
            category=cat_obj, name__iexact=raw_subcat
        ).first()
        if subcat_obj is None:
            notes.append(
                f"SubCategory '{raw_subcat}' not found under Category '{cat_obj.name}'"
            )
            return ResolutionResult(
                subcategory=None,
                mapping_status=SKU.MappingStatus.UNMAPPED,
                mapping_note="; ".join(notes),
                raw_location=raw_loc,
                raw_department=raw_dept,
                raw_category=raw_cat,
                raw_subcategory=raw_subcat,
            )

        status = (
            SKU.MappingStatus.NORMALIZED
            if loc_normalized
            else SKU.MappingStatus.MATCHED
        )
        return ResolutionResult(
            subcategory=subcat_obj,
            mapping_status=status,
            mapping_note="; ".join(notes),
            raw_location=raw_loc,
            raw_department=raw_dept,
            raw_category=raw_cat,
            raw_subcategory=raw_subcat,
        )


def search_skus(
    *,
    location: Optional[str] = None,
    department: Optional[str] = None,
    category: Optional[str] = None,
    subcategory: Optional[str] = None,
    mapping_status: Optional[str] = None,
) -> QuerySet[SKU]:
    """Filter SKUs by canonical taxonomy and/or unmapped raw metadata attributes."""
    qs = SKU.objects.select_related(
        "subcategory",
        "subcategory__category",
        "subcategory__category__department",
        "subcategory__category__department__location",
    )

    if location and clean_text(location):
        canonical_loc, _ = normalize_location_name(location)
        raw_variants = _location_query_variants(location)
        raw_q = Q()
        for variant in raw_variants:
            raw_q |= Q(raw_location__iexact=variant)
        qs = qs.filter(
            Q(subcategory__category__department__location__name__iexact=canonical_loc)
            | (Q(subcategory__isnull=True) & raw_q)
        )

    if department and clean_text(department):
        dept_val = clean_text(department)
        qs = qs.filter(
            Q(subcategory__category__department__name__iexact=dept_val)
            | (Q(subcategory__isnull=True) & Q(raw_department__iexact=dept_val))
        )

    if category and clean_text(category):
        cat_val = clean_text(category)
        qs = qs.filter(
            Q(subcategory__category__name__iexact=cat_val)
            | (Q(subcategory__isnull=True) & Q(raw_category__iexact=cat_val))
        )

    if subcategory and clean_text(subcategory):
        subcat_val = clean_text(subcategory)
        qs = qs.filter(
            Q(subcategory__name__iexact=subcat_val)
            | (Q(subcategory__isnull=True) & Q(raw_subcategory__iexact=subcat_val))
        )

    if mapping_status and clean_text(mapping_status):
        qs = qs.filter(mapping_status__iexact=clean_text(mapping_status))

    logger.debug(
        "Executed SKU search (location=%r, department=%r, category=%r, subcategory=%r, status=%r)",
        location,
        department,
        category,
        subcategory,
        mapping_status,
    )
    return qs
