"""Django admin registrations for retail metadata and SKU models."""

from django.contrib import admin

from catalog.models import Category, Department, Location, SKU, SubCategory

admin.site.register(Location)
admin.site.register(Department)
admin.site.register(Category)
admin.site.register(SubCategory)
admin.site.register(SKU)
