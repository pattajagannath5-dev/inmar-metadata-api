from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import Category, Department, Location, SKU, SubCategory


class MetadataHierarchyAPITests(APITestCase):
    def setUp(self):
        self.loc = Location.objects.create(name="Perimeter", description="Outer ring")
        self.dept = Department.objects.create(
            location=self.loc, name="Bakery", description="Fresh baked goods"
        )
        self.cat = Category.objects.create(
            department=self.dept, name="Bakery Bread", description="Breads"
        )
        self.subcat = SubCategory.objects.create(
            category=self.cat, name="Bagels", description="Bagels"
        )

    def test_nested_metadata_crud_flow(self):
        # GET list at each level
        resp = self.client.get("/api/v1/location/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp.data), 1)

        dept_list_url = f"/api/v1/location/{self.loc.id}/department/"
        cat_list_url = f"{dept_list_url}{self.dept.id}/category/"
        subcat_list_url = f"{cat_list_url}{self.cat.id}/subcategory/"

        # POST new subcategory
        create_resp = self.client.post(
            subcat_list_url,
            {"name": "Flatbreads", "description": "Artisan flatbreads"},
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        new_subcat_id = create_resp.data["id"]

        # PUT update subcategory
        detail_url = f"{subcat_list_url}{new_subcat_id}/"
        update_resp = self.client.put(
            detail_url,
            {"name": "Flatbreads", "description": "Updated description"},
            format="json",
        )
        self.assertEqual(update_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(update_resp.data["description"], "Updated description")

        # DELETE leaf subcategory succeeds
        delete_resp = self.client.delete(detail_url)
        self.assertEqual(delete_resp.status_code, status.HTTP_204_NO_CONTENT)

    def test_delete_rejected_when_children_exist(self):
        # Location has Department child
        loc_del = self.client.delete(f"/api/v1/location/{self.loc.id}/")
        self.assertEqual(loc_del.status_code, status.HTTP_409_CONFLICT)

        # Department has Category child
        dept_del = self.client.delete(
            f"/api/v1/location/{self.loc.id}/department/{self.dept.id}/"
        )
        self.assertEqual(dept_del.status_code, status.HTTP_409_CONFLICT)

        # Category has SubCategory child
        cat_del = self.client.delete(
            f"/api/v1/location/{self.loc.id}/department/{self.dept.id}/category/{self.cat.id}/"
        )
        self.assertEqual(cat_del.status_code, status.HTTP_409_CONFLICT)

        # SubCategory has SKU child
        SKU.objects.create(
            sku=999,
            name="Test Bagel",
            subcategory=self.subcat,
            raw_location="Perimeter",
            raw_department="Bakery",
            raw_category="Bakery Bread",
            raw_subcategory="Bagels",
            mapping_status=SKU.MappingStatus.MATCHED,
        )
        subcat_del = self.client.delete(
            f"/api/v1/location/{self.loc.id}/department/{self.dept.id}/category/{self.cat.id}/subcategory/{self.subcat.id}/"
        )
        self.assertEqual(subcat_del.status_code, status.HTTP_409_CONFLICT)

    def test_parent_mismatch_returns_404(self):
        other_loc = Location.objects.create(name="Center", description="Center aisles")
        resp = self.client.get(
            f"/api/v1/location/{other_loc.id}/department/{self.dept.id}/category/"
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_case_insensitive_duplicate_rejected(self):
        resp = self.client.post(
            "/api/v1/location/",
            {"name": "perimeter", "description": "Duplicate"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class SeedAndSKUSearchTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_data")

    def test_seed_counts_and_mapping_statuses(self):
        self.assertEqual(Location.objects.count(), 2)
        self.assertEqual(Department.objects.count(), 8)
        self.assertEqual(SKU.objects.count(), 18)

        # SKU 1 & 14 normalized from Permiter -> Perimeter
        sku1 = SKU.objects.get(sku=1)
        self.assertEqual(sku1.mapping_status, SKU.MappingStatus.NORMALIZED)
        self.assertEqual(sku1.raw_location, "Permiter")
        self.assertEqual(sku1.subcategory.category.department.location.name, "Perimeter")

        # SKU 18 trimmed whitespace -> MATCHED
        sku18 = SKU.objects.get(sku=18)
        self.assertEqual(sku18.mapping_status, SKU.MappingStatus.MATCHED)
        self.assertEqual(sku18.name, "SKUDESC18")

        # Unmapped SKUs preserved cleanly
        for unmapped_id in (4, 6, 9, 13, 17):
            sku = SKU.objects.get(sku=unmapped_id)
            self.assertEqual(sku.mapping_status, SKU.MappingStatus.UNMAPPED)
            self.assertIsNone(sku.subcategory)

    def test_prompt_example_bagels_returns_skus_1_and_14(self):
        # GET query params
        resp = self.client.get(
            "/api/v1/sku/",
            {
                "location": "Perimeter",
                "department": "Bakery",
                "category": "Bakery Bread",
                "subcategory": "Bagels",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual([item["sku"] for item in resp.data], [1, 14])

        # POST /api/v1/sku/search/
        post_resp = self.client.post(
            reverse("sku-search"),
            {
                "location": "Perimeter",
                "department": "Bakery",
                "category": "Bakery Bread",
                "subcategory": "Bagels",
            },
            format="json",
        )
        self.assertEqual(post_resp.status_code, status.HTTP_200_OK)
        self.assertEqual([item["sku"] for item in post_resp.data], [1, 14])

    def test_unmapped_sku_still_searchable(self):
        resp = self.client.get(
            "/api/v1/sku/",
            {
                "location": "Center",
                "department": "Grocery",
                "category": "Crackers",
                "subcategory": "Rice Cakes",
            },
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual([item["sku"] for item in resp.data], [6])

    def test_create_sku_via_api_resolves_metadata(self):
        resp = self.client.post(
            "/api/v1/sku/",
            {
                "sku": 100,
                "name": "SKUDESC100",
                "location": "Permiter",
                "department": "Floral",
                "category": "Plants",
                "subcategory": "Plants",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["mapping_status"], SKU.MappingStatus.NORMALIZED)
        self.assertEqual(resp.data["location"], "Perimeter")

    def test_health_check_endpoint(self):
        resp = self.client.get("/health/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json(), {"status": "ok", "database": "connected"})

