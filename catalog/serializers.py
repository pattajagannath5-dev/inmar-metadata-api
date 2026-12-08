"""DRF serializers for hierarchical retail metadata and SKU payloads."""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from catalog.models import Category, Department, Location, SKU, SubCategory
from catalog.services import TaxonomyResolver, clean_text


class UniqueNameValidationMixin:
    """Validate non-blank, case-insensitive uniqueness within an optional parent scope."""

    parent_kwarg: str | None = None
    parent_field: str | None = None

    def validate_name(self, value: str) -> str:
        """Trim whitespace and reject blank or duplicate names in the target scope."""
        cleaned = clean_text(value)
        if not cleaned:
            raise serializers.ValidationError("Name cannot be blank.")

        model = self.Meta.model
        qs = model.objects.filter(name__iexact=cleaned)
        if self.parent_field and self.parent_kwarg:
            parent_id = self.context.get(self.parent_kwarg)
            if parent_id is not None:
                qs = qs.filter(**{f"{self.parent_field}_id": parent_id})

        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)

        if qs.exists():
            raise serializers.ValidationError(
                f"{model.__name__} with name '{cleaned}' already exists in this scope."
            )
        return cleaned


class LocationSerializer(UniqueNameValidationMixin, serializers.ModelSerializer):
    """Serializer for top-level retail Location resources."""

    class Meta:
        model = Location
        fields = ["id", "name", "description", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class DepartmentSerializer(UniqueNameValidationMixin, serializers.ModelSerializer):
    """Serializer for Department resources nested under a Location."""

    parent_kwarg = "location_id"
    parent_field = "location"
    location_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Department
        fields = ["id", "location_id", "name", "description", "created_at", "updated_at"]
        read_only_fields = ["id", "location_id", "created_at", "updated_at"]


class CategorySerializer(UniqueNameValidationMixin, serializers.ModelSerializer):
    """Serializer for Category resources nested under a Department."""

    parent_kwarg = "department_id"
    parent_field = "department"
    department_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ["id", "department_id", "name", "description", "created_at", "updated_at"]
        read_only_fields = ["id", "department_id", "created_at", "updated_at"]


class SubCategorySerializer(UniqueNameValidationMixin, serializers.ModelSerializer):
    """Serializer for SubCategory resources nested under a Category."""

    parent_kwarg = "category_id"
    parent_field = "category"
    category_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = SubCategory
        fields = ["id", "category_id", "name", "description", "created_at", "updated_at"]
        read_only_fields = ["id", "category_id", "created_at", "updated_at"]


class SKUSerializer(serializers.ModelSerializer):
    """Serializer for SKUs exposing resolved canonical taxonomy alongside raw feed values."""

    location = serializers.CharField(
        source="raw_location", required=False, allow_blank=False
    )
    department = serializers.CharField(
        source="raw_department", required=False, allow_blank=False
    )
    category = serializers.CharField(
        source="raw_category", required=False, allow_blank=False
    )
    subcategory = serializers.CharField(
        source="raw_subcategory", required=False, allow_blank=False
    )
    subcategory_id = serializers.PrimaryKeyRelatedField(
        source="subcategory",
        queryset=SubCategory.objects.select_related(
            "category__department__location"
        ).all(),
        required=False,
        allow_null=True,
    )
    raw_metadata = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = SKU
        fields = [
            "sku",
            "name",
            "location",
            "department",
            "category",
            "subcategory",
            "subcategory_id",
            "mapping_status",
            "mapping_note",
            "raw_metadata",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "mapping_status",
            "mapping_note",
            "raw_metadata",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(
        {
            "type": "object",
            "properties": {
                "location": {"type": "string"},
                "department": {"type": "string"},
                "category": {"type": "string"},
                "subcategory": {"type": "string"},
            },
        }
    )
    def get_raw_metadata(self, obj: SKU) -> dict[str, str]:
        """Return the trimmed raw feed metadata strings captured for this SKU."""
        return {
            "location": obj.raw_location,
            "department": obj.raw_department,
            "category": obj.raw_category,
            "subcategory": obj.raw_subcategory,
        }

    def to_representation(self, instance: SKU) -> dict:
        """Render canonical metadata names when linked, falling back to raw feed values."""
        return {
            "sku": instance.sku,
            "name": instance.name,
            "location": (
                instance.subcategory.category.department.location.name
                if instance.subcategory
                else instance.raw_location
            ),
            "department": (
                instance.subcategory.category.department.name
                if instance.subcategory
                else instance.raw_department
            ),
            "category": (
                instance.subcategory.category.name
                if instance.subcategory
                else instance.raw_category
            ),
            "subcategory": (
                instance.subcategory.name
                if instance.subcategory
                else instance.raw_subcategory
            ),
            "subcategory_id": instance.subcategory_id,
            "mapping_status": instance.mapping_status,
            "mapping_note": instance.mapping_note,
            "raw_metadata": self.get_raw_metadata(instance),
            "created_at": serializers.DateTimeField().to_representation(
                instance.created_at
            ),
            "updated_at": serializers.DateTimeField().to_representation(
                instance.updated_at
            ),
        }

    def validate_name(self, value: str) -> str:
        """Trim whitespace and reject blank SKU names."""
        cleaned = clean_text(value)
        if not cleaned:
            raise serializers.ValidationError("SKU name cannot be blank.")
        return cleaned

    def validate(self, attrs: dict) -> dict:
        """Ensure new SKUs provide either subcategory_id or all four metadata strings."""
        if self.instance is None:
            has_subcat_id = attrs.get("subcategory") is not None
            has_all_names = all(
                attrs.get(k)
                for k in (
                    "raw_location",
                    "raw_department",
                    "raw_category",
                    "raw_subcategory",
                )
            )
            if not has_subcat_id and not has_all_names:
                raise serializers.ValidationError(
                    "Provide either 'subcategory_id' or all four metadata fields: "
                    "'location', 'department', 'category', 'subcategory'."
                )
        return attrs

    def _apply_resolution(
        self, validated_data: dict, instance: SKU | None = None
    ) -> dict:
        """Populate canonical subcategory link and mapping_status from inputs."""
        subcat_obj = validated_data.pop("subcategory", None)
        raw_keys = ("raw_location", "raw_department", "raw_category", "raw_subcategory")
        has_any_raw_input = any(k in validated_data for k in raw_keys)

        if subcat_obj is not None and not has_any_raw_input:
            validated_data["subcategory"] = subcat_obj
            validated_data["raw_location"] = subcat_obj.category.department.location.name
            validated_data["raw_department"] = subcat_obj.category.department.name
            validated_data["raw_category"] = subcat_obj.category.name
            validated_data["raw_subcategory"] = subcat_obj.name
            validated_data["mapping_status"] = SKU.MappingStatus.MATCHED
            validated_data["mapping_note"] = ""
            return validated_data

        if instance is None or has_any_raw_input:
            loc = validated_data.get(
                "raw_location", instance.raw_location if instance else ""
            )
            dept = validated_data.get(
                "raw_department", instance.raw_department if instance else ""
            )
            cat = validated_data.get(
                "raw_category", instance.raw_category if instance else ""
            )
            subcat = validated_data.get(
                "raw_subcategory", instance.raw_subcategory if instance else ""
            )
            res = TaxonomyResolver.resolve(loc, dept, cat, subcat)
            validated_data["subcategory"] = res.subcategory
            validated_data["raw_location"] = res.raw_location
            validated_data["raw_department"] = res.raw_department
            validated_data["raw_category"] = res.raw_category
            validated_data["raw_subcategory"] = res.raw_subcategory
            validated_data["mapping_status"] = res.mapping_status
            validated_data["mapping_note"] = res.mapping_note

        return validated_data

    def create(self, validated_data: dict) -> SKU:
        """Create a SKU after resolving its metadata taxonomy."""
        fields = self._apply_resolution(validated_data)
        return SKU.objects.create(**fields)

    def update(self, instance: SKU, validated_data: dict) -> SKU:
        """Update a SKU and re-resolve metadata if taxonomy fields changed."""
        fields = self._apply_resolution(validated_data, instance=instance)
        for attr, value in fields.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class SKUSearchRequestSerializer(serializers.Serializer):
    """Input payload serializer for POST /api/v1/sku/search/."""

    location = serializers.CharField(required=False, allow_blank=True, default="")
    department = serializers.CharField(required=False, allow_blank=True, default="")
    category = serializers.CharField(required=False, allow_blank=True, default="")
    subcategory = serializers.CharField(required=False, allow_blank=True, default="")
    mapping_status = serializers.ChoiceField(
        choices=SKU.MappingStatus.choices,
        required=False,
    )
