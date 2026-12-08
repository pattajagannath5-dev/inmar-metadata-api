from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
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


class ProtectedDeleteMixin:
    """Reject DELETE with 409 Conflict whenever dependent child records exist."""

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError as exc:
            count = len(exc.protected_objects)
            return Response(
                {
                    "detail": (
                        f"Cannot delete {instance.__class__.__name__} '{instance}' "
                        f"because {count} child record(s) still reference it."
                    ),
                    "protected_count": count,
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class LocationViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer


class DepartmentViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    serializer_class = DepartmentSerializer

    def _get_location(self) -> Location:
        return get_object_or_404(Location, pk=self.kwargs["location_pk"])

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Department.objects.none()
        location = self._get_location()
        return Department.objects.filter(location=location)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if "location_pk" in self.kwargs:
            context["location_id"] = self.kwargs["location_pk"]
        return context

    def perform_create(self, serializer):
        serializer.save(location=self._get_location())


class CategoryViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    serializer_class = CategorySerializer

    def _get_department(self) -> Department:
        return get_object_or_404(
            Department,
            pk=self.kwargs["department_pk"],
            location_id=self.kwargs["location_pk"],
        )

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Category.objects.none()
        department = self._get_department()
        return Category.objects.filter(department=department)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if "department_pk" in self.kwargs:
            context["department_id"] = self.kwargs["department_pk"]
        return context

    def perform_create(self, serializer):
        serializer.save(department=self._get_department())


class SubCategoryViewSet(ProtectedDeleteMixin, viewsets.ModelViewSet):
    serializer_class = SubCategorySerializer

    def _get_category(self) -> Category:
        return get_object_or_404(
            Category,
            pk=self.kwargs["category_pk"],
            department_id=self.kwargs["department_pk"],
            department__location_id=self.kwargs["location_pk"],
        )

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SubCategory.objects.none()
        category = self._get_category()
        return SubCategory.objects.filter(category=category)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if "category_pk" in self.kwargs:
            context["category_id"] = self.kwargs["category_pk"]
        return context

    def perform_create(self, serializer):
        serializer.save(category=self._get_category())


class SKUViewSet(viewsets.ModelViewSet):
    serializer_class = SKUSerializer
    lookup_field = "sku"

    def get_queryset(self):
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
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)
