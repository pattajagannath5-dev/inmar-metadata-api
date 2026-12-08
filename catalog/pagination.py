"""Pagination classes for the catalog API."""

from rest_framework.pagination import PageNumberPagination


class StandardResultsSetPagination(PageNumberPagination):
    """Default page-number pagination supporting client-adjustable page sizes."""

    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100
