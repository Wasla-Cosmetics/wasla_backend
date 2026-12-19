from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.catalog.models import Brand, Category, Product, ProductReview, Store


@override_settings(MEDIA_ROOT=Path("/tmp/wasla_test_media"))
class StoreBrandModelTests(TestCase):
    @staticmethod
    def image(name="image.jpg"):
        return ContentFile(b"file_content", name=name)

    def test_product_links_category_stores_and_brand_directly(self):
        brand = Brand.objects.create(title="Wasla", image=self.image("brand.jpg"))
        store = Store.objects.create(
            title="Cairo",
            image=self.image("store.jpg"),
        )
        category = Category.objects.create(
            title="Skin Care",
            image=self.image("category.jpg"),
        )
        category.stores.add(store)
        product = Product.objects.create(
            category=category,
            brand=brand,
            title="Cleanser",
            description="Gentle daily cleanser",
            image=self.image("product.jpg"),
            default_price="150.00",
        )

        self.assertEqual(list(product.category.stores.all()), [store])
        self.assertEqual(product.brand, brand)
        self.assertFalse(hasattr(product, "store_id"))
        self.assertEqual(product.brand_id, brand.id)
        self.assertFalse(hasattr(store, "brand_id"))

    def test_category_can_belong_to_multiple_stores_with_independent_tree(self):
        cairo = Store.objects.create(title="Cairo")
        alexandria = Store.objects.create(title="Alexandria")
        parent = Category.objects.create(title="Skin Care")
        parent.stores.add(cairo)
        child = Category(title="Face Care", parent=parent)
        child.full_clean()
        child.save()
        child.stores.add(cairo, alexandria)

        self.assertEqual(set(child.stores.all()), {cairo, alexandria})
        self.assertEqual(child.parent, parent)

    def test_category_parent_cannot_create_a_tree_cycle(self):
        store = Store.objects.create(title="Cairo")
        parent = Category.objects.create(title="Skin Care")
        parent.stores.add(store)
        child = Category.objects.create(parent=parent, title="Face Care")
        child.stores.add(store)

        parent.parent = child

        with self.assertRaises(ValidationError):
            parent.full_clean()

    def test_populated_brand_is_protected_and_store_delete_unlinks_categories(self):
        brand = Brand.objects.create(title="Wasla")
        store = Store.objects.create(title="Cairo")
        category = Category.objects.create(title="Skin Care")
        category.stores.add(store)
        Product.objects.create(
            category=category,
            brand=brand,
            title="Cleanser",
            description="Gentle cleanser",
            default_price="100.00",
        )

        store.delete()
        category.refresh_from_db()
        self.assertFalse(category.stores.exists())

        with self.assertRaises(ProtectedError):
            brand.delete()

    def test_categories_with_children_or_products_are_protected_from_deletion(self):
        brand = Brand.objects.create(title="Wasla")
        store = Store.objects.create(title="Cairo")
        parent = Category.objects.create(title="Skin Care")
        parent.stores.add(store)
        child = Category.objects.create(parent=parent, title="Face Care")
        child.stores.add(store)
        product_category = Category.objects.create(title="Makeup")
        product_category.stores.add(store)
        Product.objects.create(
            category=product_category,
            brand=brand,
            title="Lipstick",
            description="Matte lipstick",
            default_price="100.00",
        )

        with self.assertRaises(ProtectedError):
            parent.delete()

        with self.assertRaises(ProtectedError):
            product_category.delete()


@override_settings(MEDIA_ROOT=Path("/tmp/wasla_test_media"))
class StoreBrandApiTests(APITestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser(
            phone="+201000000301",
            email="catalog-admin@example.com",
            full_name="Catalog Admin",
            password="NileBridgePass123!",
        )
        self.brand = Brand.objects.create(
            title_en="Luma",
            title_ar="لوما",
            is_published=True,
        )
        self.store = Store.objects.create(
            title_en="Cairo",
            title_ar="القاهرة",
            is_published=True,
        )

    def auth_headers(self):
        token = RefreshToken.for_user(self.admin)
        return {"HTTP_AUTHORIZATION": f"Bearer {token.access_token}"}

    def test_public_lists_localize_brand_and_store_responses(self):
        brand_response = self.client.get(
            reverse("brands-list"),
            HTTP_ACCEPT_LANGUAGE="ar",
        )
        store_response = self.client.get(
            reverse("stores-list"),
            HTTP_ACCEPT_LANGUAGE="all",
        )

        self.assertEqual(brand_response.status_code, status.HTTP_200_OK)
        brand = next(
            item for item in brand_response.data["data"] if item["id"] == self.brand.id
        )
        self.assertEqual(brand["title"], "لوما")
        self.assertNotIn("title_en", brand)
        self.assertEqual(store_response.status_code, status.HTTP_200_OK)
        store = next(
            item for item in store_response.data["data"] if item["id"] == self.store.id
        )
        self.assertEqual(store["title_en"], "Cairo")
        self.assertEqual(store["title_ar"], "القاهرة")

    def test_admin_can_create_complete_catalog_hierarchy(self):
        brand_response = self.client.post(
            reverse("brands-list"),
            {"title": "New Brand"},
            **self.auth_headers(),
            format="json",
        )
        store_response = self.client.post(
            reverse("stores-list"),
            {"title": "Giza"},
            **self.auth_headers(),
            format="json",
        )
        category_response = self.client.post(
            reverse("categories-list"),
            {
                "store_ids": [store_response.data["data"]["id"]],
                "title": "Hair Care",
                "parent": None,
            },
            **self.auth_headers(),
            format="json",
        )
        product_response = self.client.post(
            reverse("products-list"),
            {
                "category_id": category_response.data["data"]["id"],
                "brand_id": brand_response.data["data"]["id"],
                "title": "Hair Oil",
                "description": "Nourishing hair oil",
                "default_price": "200.00",
            },
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(brand_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(store_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(category_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(product_response.status_code, status.HTTP_201_CREATED)
        category = product_response.data["data"]["category"]
        self.assertEqual(category["stores"][0]["title"], "Giza")
        self.assertEqual(product_response.data["data"]["brand"]["title"], "New Brand")

    def test_non_admin_cannot_create_brand_or_store(self):
        for route, payload in (
            ("brands-list", {"title": "Blocked Brand"}),
            ("stores-list", {"title": "Blocked"}),
        ):
            with self.subTest(route=route):
                response = self.client.post(reverse(route), payload, format="json")
                self.assertIn(
                    response.status_code,
                    (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
                )

    def test_api_rejects_category_without_stores_and_accepts_multiple_stores(self):
        other_store = Store.objects.create(title="Alexandria")

        missing_store_response = self.client.post(
            reverse("categories-list"),
            {"title": "Skin Care"},
            **self.auth_headers(),
            format="json",
        )
        multi_store_response = self.client.post(
            reverse("categories-list"),
            {
                "title": "Skin Care",
                "store_ids": [self.store.id, other_store.id],
            },
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(
            missing_store_response.status_code, status.HTTP_400_BAD_REQUEST
        )
        self.assertIn("store_ids", missing_store_response.data["errors"])
        self.assertEqual(multi_store_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            {store["id"] for store in multi_store_response.data["data"]["stores"]},
            {self.store.id, other_store.id},
        )

    def test_multi_store_category_does_not_duplicate_products_or_review_counts(self):
        other_store = Store.objects.create(title_en="Alexandria", is_published=True)
        category = Category.objects.create(title="Skin Care", is_published=True)
        category.stores.add(self.store, other_store)
        product = Product.objects.create(
            category=category,
            brand=self.brand,
            title_en="Cleanser",
            description_en="Gentle cleanser",
            default_price="100.00",
            is_published=True,
        )
        ProductReview.objects.create(
            product=product,
            user=self.admin,
            rating=5,
            description="Great cleanser.",
        )

        products_response = self.client.get(reverse("products-list"))
        categories_response = self.client.get(reverse("categories-list"))

        self.assertEqual(products_response.data["pagination"]["count"], 1)
        self.assertEqual(products_response.data["data"][0]["reviews_count"], 1)
        self.assertEqual(categories_response.data["pagination"]["count"], 1)

    def test_api_rejects_category_parent_cycles(self):
        parent = Category.objects.create(title="Skin Care")
        parent.stores.add(self.store)
        child = Category.objects.create(parent=parent, title="Face Care")
        child.stores.add(self.store)

        for invalid_parent in (parent, child):
            with self.subTest(invalid_parent=invalid_parent.id):
                response = self.client.patch(
                    reverse("categories-detail", args=[parent.id]),
                    {"parent": invalid_parent.id},
                    **self.auth_headers(),
                    format="json",
                )

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn("parent", response.data["errors"])

    def test_populated_category_delete_returns_conflict(self):
        category = Category.objects.create(title="Skin Care")
        category.stores.add(self.store)
        Product.objects.create(
            category=category,
            brand=self.brand,
            title="Cleanser",
            description="Gentle cleanser",
            default_price="100.00",
        )

        response = self.client.delete(
            reverse("categories-detail", args=[category.id]),
            **self.auth_headers(),
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(Category.objects.filter(pk=category.pk).exists())

    def test_populated_brand_delete_returns_conflict_and_store_delete_unlinks_categories(
        self,
    ):
        category = Category.objects.create(title="Skin Care")
        category.stores.add(self.store)
        Product.objects.create(
            category=category,
            brand=self.brand,
            title="Cleanser",
            description="Gentle cleanser",
            default_price="100.00",
        )

        store_response = self.client.delete(
            reverse("stores-detail", args=[self.store.id]),
            **self.auth_headers(),
        )
        brand_response = self.client.delete(
            reverse("brands-detail", args=[self.brand.id]),
            **self.auth_headers(),
        )

        self.assertEqual(store_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertTrue(Category.objects.filter(pk=category.pk).exists())
        self.assertFalse(category.stores.exists())
        self.assertEqual(brand_response.status_code, status.HTTP_409_CONFLICT)

    def test_filters_match_titles_in_any_language_and_hierarchy_ids(self):
        category = Category.objects.create(
            title_en="Skin Care",
            title_ar="العناية بالبشرة",
            is_published=True,
        )
        category.stores.add(self.store)
        product = Product.objects.create(
            category=category,
            brand=self.brand,
            title_en="Cleanser",
            title_ar="غسول",
            description_en="Gentle cleanser",
            description_ar="غسول لطيف",
            default_price="100.00",
            is_published=True,
        )

        cases = (
            ("brands-list", {"title": "لوما"}, self.brand.id),
            ("stores-list", {"title": "القاهرة"}, self.store.id),
            ("categories-list", {"store_title": "القاهرة"}, category.id),
            ("categories-list", {"store": self.store.id}, category.id),
            ("products-list", {"brand_title": "لوما"}, product.id),
            ("products-list", {"store": self.store.id}, product.id),
        )

        for route, query, expected_id in cases:
            with self.subTest(route=route, query=query):
                response = self.client.get(
                    reverse(route),
                    query,
                    HTTP_ACCEPT_LANGUAGE="en",
                )
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(response.data["pagination"]["count"], 1)
                self.assertEqual(response.data["data"][0]["id"], expected_id)
