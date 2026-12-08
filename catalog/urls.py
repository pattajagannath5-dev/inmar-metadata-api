"""Nested and top-level DRF router definitions for the catalog API."""

from django.urls import include, path
from rest_framework_nested import routers

from catalog.views import (
    CategoryViewSet,
    DepartmentViewSet,
    LocationViewSet,
    SKUViewSet,
    SubCategoryViewSet,
)

router = routers.DefaultRouter()
router.register(r"location", LocationViewSet, basename="location")
router.register(r"sku", SKUViewSet, basename="sku")

location_router = routers.NestedDefaultRouter(router, r"location", lookup="location")
location_router.register(
    r"department", DepartmentViewSet, basename="location-department"
)

department_router = routers.NestedDefaultRouter(
    location_router, r"department", lookup="department"
)
department_router.register(
    r"category", CategoryViewSet, basename="department-category"
)

category_router = routers.NestedDefaultRouter(
    department_router, r"category", lookup="category"
)
category_router.register(
    r"subcategory", SubCategoryViewSet, basename="category-subcategory"
)

urlpatterns = [
    path("", include(router.urls)),
    path("", include(location_router.urls)),
    path("", include(department_router.urls)),
    path("", include(category_router.urls)),
]
