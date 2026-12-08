"""Views and DRF ViewSets for the assessment landing page, metadata CRUD, and SKU API."""

import logging

from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from catalog.models import Category, Department, Location, SKU, SubCategory
from catalog.serializers import (
    CategorySerializer,
    DepartmentSerializer,
    LocationSerializer,
    SKUSearchRequestSerializer,
    SKUSerializer,
    SubCategorySerializer,
)
from catalog.services import search_skus

logger = logging.getLogger("catalog.views")


def home_view(request: HttpRequest) -> HttpResponse:
    """Render an HTML overview of the assessment architecture, live stats, and endpoints."""
    sku_stats = SKU.objects.aggregate(
        total=Count("sku"),
        matched=Count("sku", filter=Q(mapping_status=SKU.MappingStatus.MATCHED)),
        normalized=Count("sku", filter=Q(mapping_status=SKU.MappingStatus.NORMALIZED)),
        unmapped=Count("sku", filter=Q(mapping_status=SKU.MappingStatus.UNMAPPED)),
    )
    counts = {
        "locations": Location.objects.count(),
        "departments": Department.objects.count(),
        "categories": Category.objects.count(),
        "subcategories": SubCategory.objects.count(),
        "skus": sku_stats["total"],
        "matched": sku_stats["matched"],
        "normalized": sku_stats["normalized"],
        "unmapped": sku_stats["unmapped"],
    }
    return render(request, "catalog/home.html", {"counts": counts})


class LocationViewSet(viewsets.ModelViewSet):
    """CRUD ViewSet for top-level retail Locations."""

    queryset = Location.objects.all()
    serializer_class = LocationSerializer


class DepartmentViewSet(viewsets.ModelViewSet):
    """Nested CRUD ViewSet for Departments scoped to a parent Location."""

    serializer_class = DepartmentSerializer

    def _get_location(self) -> Location:
        """Fetch the parent Location or raise 404."""
        return get_object_or_404(Location, pk=self.kwargs["location_pk"])

    def get_queryset(self):
        """Return Departments belonging to the requested Location."""
        if getattr(self, "swagger_fake_view", False):
            return Department.objects.none()
        location = self._get_location()
        return Department.objects.filter(location=location)

    def get_serializer_context(self):
        """Inject parent location_id for scoped uniqueness validation."""
        context = super().get_serializer_context()
        if "location_pk" in self.kwargs:
            context["location_id"] = self.kwargs["location_pk"]
        return context

    def perform_create(self, serializer):
        """Associate the newly created Department with its parent Location."""
        serializer.save(location=self._get_location())


class CategoryViewSet(viewsets.ModelViewSet):
    """Nested CRUD ViewSet for Categories scoped to a Location and Department."""

    serializer_class = CategorySerializer

    def _get_department(self) -> Department:
        """Fetch the parent Department verified against location_pk or raise 404."""
        return get_object_or_404(
            Department,
            pk=self.kwargs["department_pk"],
            location_id=self.kwargs["location_pk"],
        )

    def get_queryset(self):
        """Return Categories belonging to the requested Department."""
        if getattr(self, "swagger_fake_view", False):
            return Category.objects.none()
        department = self._get_department()
        return Category.objects.filter(department=department)

    def get_serializer_context(self):
        """Inject parent department_id for scoped uniqueness validation."""
        context = super().get_serializer_context()
        if "department_pk" in self.kwargs:
            context["department_id"] = self.kwargs["department_pk"]
        return context

    def perform_create(self, serializer):
        """Associate the newly created Category with its parent Department."""
        serializer.save(department=self._get_department())


class SubCategoryViewSet(viewsets.ModelViewSet):
    """Nested CRUD ViewSet for SubCategories scoped to Location, Department, and Category."""

    serializer_class = SubCategorySerializer

    def _get_category(self) -> Category:
        """Fetch the parent Category verified against the full ancestor chain or raise 404."""
        return get_object_or_404(
            Category,
            pk=self.kwargs["category_pk"],
            department_id=self.kwargs["department_pk"],
            department__location_id=self.kwargs["location_pk"],
        )

    def get_queryset(self):
        """Return SubCategories belonging to the requested Category."""
        if getattr(self, "swagger_fake_view", False):
            return SubCategory.objects.none()
        category = self._get_category()
        return SubCategory.objects.filter(category=category)

    def get_serializer_context(self):
        """Inject parent category_id for scoped uniqueness validation."""
        context = super().get_serializer_context()
        if "category_pk" in self.kwargs:
            context["category_id"] = self.kwargs["category_pk"]
        return context

    def perform_create(self, serializer):
        """Associate the newly created SubCategory with its parent Category."""
        serializer.save(category=self._get_category())


class SKUViewSet(viewsets.ModelViewSet):
    """CRUD and metadata-matching ViewSet for product SKUs."""

    serializer_class = SKUSerializer
    lookup_field = "sku"

    def get_queryset(self):
        """Filter SKUs by optional metadata query parameters."""
        params = self.request.query_params
        return search_skus(
            location=params.get("location"),
            department=params.get("department"),
            category=params.get("category"),
            subcategory=params.get("subcategory"),
            mapping_status=params.get("mapping_status"),
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("location", str, OpenApiParameter.QUERY, required=False),
            OpenApiParameter("department", str, OpenApiParameter.QUERY, required=False),
            OpenApiParameter("category", str, OpenApiParameter.QUERY, required=False),
            OpenApiParameter("subcategory", str, OpenApiParameter.QUERY, required=False),
            OpenApiParameter(
                "mapping_status",
                str,
                OpenApiParameter.QUERY,
                required=False,
                enum=["MATCHED", "NORMALIZED", "UNMAPPED"],
            ),
        ]
    )
    def list(self, request, *args, **kwargs):
        """Return a paginated list of SKUs matching optional metadata filters."""
        return super().list(request, *args, **kwargs)

    @extend_schema(
        request=SKUSearchRequestSerializer,
        responses=SKUSerializer(many=True),
        description=(
            "Match SKUs against input metadata fields "
            "(location, department, category, subcategory)."
        ),
    )
    @action(detail=False, methods=["post"], url_path="search")
    def search(self, request):
        """Return paginated SKUs matching the JSON metadata filter payload."""
        query_serializer = SKUSearchRequestSerializer(data=request.data)
        query_serializer.is_valid(raise_exception=True)
        filters = query_serializer.validated_data
        qs = search_skus(
            location=filters.get("location"),
            department=filters.get("department"),
            category=filters.get("category"),
            subcategory=filters.get("subcategory"),
            mapping_status=filters.get("mapping_status"),
        )
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)
