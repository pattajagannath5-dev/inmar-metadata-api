"""Relational models for the 4-level retail metadata hierarchy and SKU catalog."""

from django.db import models
from django.db.models.functions import Lower


class TimestampedModel(models.Model):
    """Abstract base model providing automatic creation and update timestamps."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Location(TimestampedModel):
    """Top-level retail location (e.g., Perimeter, Center)."""

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="uq_location_name_ci",
            )
        ]

    def __str__(self) -> str:
        """Return the location name."""
        return self.name


class Department(TimestampedModel):
    """Department scoped under a Location (e.g., Bakery, Dairy)."""

    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="departments",
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                models.F("location"),
                Lower("name"),
                name="uq_department_location_name_ci",
            )
        ]

    def __str__(self) -> str:
        """Return the hierarchical display path for the department."""
        return f"{self.location.name} > {self.name}"


class Category(TimestampedModel):
    """Category scoped under a Department (e.g., Bakery Bread)."""

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="categories",
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(
                models.F("department"),
                Lower("name"),
                name="uq_category_department_name_ci",
            )
        ]

    def __str__(self) -> str:
        """Return the hierarchical display path for the category."""
        return f"{self.department} > {self.name}"


class SubCategory(TimestampedModel):
    """SubCategory scoped under a Category (e.g., Bagels)."""

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="subcategories",
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "subcategories"
        constraints = [
            models.UniqueConstraint(
                models.F("category"),
                Lower("name"),
                name="uq_subcategory_category_name_ci",
            )
        ]

    def __str__(self) -> str:
        """Return the hierarchical display path for the subcategory."""
        return f"{self.category} > {self.name}"


class SKU(TimestampedModel):
    """Product SKU linked to canonical metadata when resolvable, preserving raw feed values."""

    class MappingStatus(models.TextChoices):
        """Resolution outcome comparing raw SKU metadata to canonical taxonomy."""

        MATCHED = "MATCHED", "Matched"
        NORMALIZED = "NORMALIZED", "Normalized"
        UNMAPPED = "UNMAPPED", "Unmapped"

    sku = models.PositiveIntegerField(primary_key=True)
    name = models.CharField(max_length=150)
    subcategory = models.ForeignKey(
        SubCategory,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="skus",
    )
    raw_location = models.CharField(max_length=120, db_index=True)
    raw_department = models.CharField(max_length=120, db_index=True)
    raw_category = models.CharField(max_length=120, db_index=True)
    raw_subcategory = models.CharField(max_length=120, db_index=True)
    mapping_status = models.CharField(
        max_length=20,
        choices=MappingStatus.choices,
        default=MappingStatus.UNMAPPED,
        db_index=True,
    )
    mapping_note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["sku"]
        verbose_name = "SKU"
        verbose_name_plural = "SKUs"

    def __str__(self) -> str:
        """Return the SKU identifier and name."""
        return f"{self.sku} - {self.name}"
