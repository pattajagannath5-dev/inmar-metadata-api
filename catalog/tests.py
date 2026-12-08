"""API and service test suite for metadata hierarchy, SKU matching, pagination, and errors."""

from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import Category, Department, Location, SKU, SubCategory


class MetadataHierarchyAPITests(APITestCase):
    """Tests for nested metadata CRUD, delete protection, and uniform error envelopes."""

    def setUp(self):
        """Create a minimal 4-level metadata branch for hierarchy CRUD tests."""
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
        """Verify GET list pagination, POST create, PUT update, and leaf DELETE."""
        resp = self.client.get("/api/v1/location/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 1)
        self.assertEqual(len(resp.data["results"]), 1)

        dept_list_url = f"/api/v1/location/{self.loc.id}/department/"
        cat_list_url = f"{dept_list_url}{self.dept.id}/category/"
        subcat_list_url = f"{cat_list_url}{self.cat.id}/subcategory/"

        create_resp = self.client.post(
            subcat_list_url,
            {"name": "Flatbreads", "description": "Artisan flatbreads"},
            format="json",
        )
        self.assertEqual(create_resp.status_code, status.HTTP_201_CREATED)
        new_subcat_id = create_resp.data["id"]

        detail_url = f"{subcat_list_url}{new_subcat_id}/"
        update_resp = self.client.put(
            detail_url,
            {"name": "Flatbreads", "description": "Updated description"},
            format="json",
        )
        self.assertEqual(update_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(update_resp.data["description"], "Updated description")

        delete_resp = self.client.delete(detail_url)
        self.assertEqual(delete_resp.status_code, status.HTTP_204_NO_CONTENT)

    def test_delete_rejected_when_children_exist(self):
        """Ensure DELETE returns 409 Conflict with uniform envelope when children exist."""
        loc_del = self.client.delete(f"/api/v1/location/{self.loc.id}/")
        self.assertEqual(loc_del.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(loc_del.data["error"]["code"], "protected_delete_conflict")
        self.assertEqual(loc_del.data["error"]["status_code"], 409)
        self.assertEqual(loc_del.data["error"]["details"]["protected_count"], 1)

        dept_del = self.client.delete(
            f"/api/v1/location/{self.loc.id}/department/{self.dept.id}/"
        )
        self.assertEqual(dept_del.status_code, status.HTTP_409_CONFLICT)

        cat_del = self.client.delete(
            f"/api/v1/location/{self.loc.id}/department/{self.dept.id}/category/{self.cat.id}/"
        )
        self.assertEqual(cat_del.status_code, status.HTTP_409_CONFLICT)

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

    def test_parent_mismatch_returns_404_envelope(self):
        """Ensure cross-branch nested URLs return a uniform 404 JSON error."""
        other_loc = Location.objects.create(name="Center", description="Center aisles")
        resp = self.client.get(
            f"/api/v1/location/{other_loc.id}/department/{self.dept.id}/category/"
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(resp.data["error"]["code"], "not_found")
        self.assertEqual(resp.data["error"]["status_code"], 404)

    def test_case_insensitive_duplicate_rejected_with_envelope(self):
        """Ensure duplicate names in the same scope return a uniform 400 error envelope."""
        resp = self.client.post(
            "/api/v1/location/",
            {"name": "perimeter", "description": "Duplicate"},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(resp.data["error"]["code"], "bad_request")
        self.assertEqual(resp.data["error"]["status_code"], 400)
        self.assertIn("name", resp.data["error"]["details"])


class SeedAndSKUSearchTests(APITestCase):
    """Tests for CSV seeding, SKU search/pagination, health check, and overview page."""

    @classmethod
    def setUpTestData(cls):
        """Seed full metadata and SKU CSV fixtures once for read/search tests."""
        call_command("seed_data")

    def test_seed_counts_and_mapping_statuses(self):
        """Verify seeded taxonomy counts and MATCHED/NORMALIZED/UNMAPPED SKU statuses."""
        self.assertEqual(Location.objects.count(), 2)
        self.assertEqual(Department.objects.count(), 8)
        self.assertEqual(SKU.objects.count(), 18)

        sku1 = SKU.objects.get(sku=1)
        self.assertEqual(sku1.mapping_status, SKU.MappingStatus.NORMALIZED)
        self.assertEqual(sku1.raw_location, "Permiter")
        self.assertEqual(sku1.subcategory.category.department.location.name, "Perimeter")

        sku18 = SKU.objects.get(sku=18)
        self.assertEqual(sku18.mapping_status, SKU.MappingStatus.MATCHED)
        self.assertEqual(sku18.name, "SKUDESC18")

        for unmapped_id in (4, 6, 9, 13, 17):
            sku = SKU.objects.get(sku=unmapped_id)
            self.assertEqual(sku.mapping_status, SKU.MappingStatus.UNMAPPED)
            self.assertIsNone(sku.subcategory)

    def test_prompt_example_bagels_returns_skus_1_and_14(self):
        """Verify GET and POST search for Bagels return SKUs 1 & 14 in paginated results."""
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
        self.assertEqual(resp.data["count"], 2)
        self.assertEqual([item["sku"] for item in resp.data["results"]], [1, 14])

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
        self.assertEqual(post_resp.data["count"], 2)
        self.assertEqual([item["sku"] for item in post_resp.data["results"]], [1, 14])

    def test_sku_pagination_query_params(self):
        """Verify page and page_size query parameters paginate SKU list responses."""
        page1 = self.client.get("/api/v1/sku/", {"page": 1, "page_size": 5})
        self.assertEqual(page1.status_code, status.HTTP_200_OK)
        self.assertEqual(page1.data["count"], 18)
        self.assertEqual(len(page1.data["results"]), 5)
        self.assertIsNotNone(page1.data["next"])

        page4 = self.client.get("/api/v1/sku/", {"page": 4, "page_size": 5})
        self.assertEqual(page4.status_code, status.HTTP_200_OK)
        self.assertEqual(len(page4.data["results"]), 3)
        self.assertIsNone(page4.data["next"])

    def test_unmapped_sku_still_searchable(self):
        """Verify UNMAPPED SKUs remain searchable via preserved raw metadata."""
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
        self.assertEqual([item["sku"] for item in resp.data["results"]], [6])

    def test_create_sku_via_api_resolves_metadata(self):
        """Verify creating a SKU via POST resolves Permiter -> Perimeter automatically."""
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
        """Verify /health/ reports database connectivity."""
        resp = self.client.get("/health/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json(), {"status": "ok", "database": "connected"})

    def test_root_overview_page(self):
        """Verify / renders the assessment explanation page with live links."""
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("Retail Meta-Data &amp; SKU REST API", resp.content.decode())
        self.assertIn("/api/docs/", resp.content.decode())
