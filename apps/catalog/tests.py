from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import Address, GuestUser
from apps.catalog.admin import (
    AdAdmin,
    BrandAdmin,
    CategoryAdmin,
    ProductAdmin,
    ProductReviewAdmin,
    StoreAdmin,
)
from apps.catalog.forms import ProductAdminForm
from apps.catalog.models import (
    Ad,
    Brand,
    Category,
    Product,
    ProductImage,
    ProductReview,
    Store,
    WishlistItem,
)
from apps.catalog.serializers import ProductSerializer
from apps.orders.models import CheckoutQuote, DeliveryArea, Order, OrderItem


def create_category(**kwargs):
    return Category.objects.create(**kwargs)


class PublicationModelTests(TestCase):
    def test_publication_window_controls_current_visibility(self):
        now = timezone.now()
        ad = Ad(
            title="Current",
            is_published=True,
            published_at=now - timedelta(minutes=1),
            unpublished_at=now + timedelta(minutes=1),
        )

        self.assertTrue(ad.is_published_at(now))
        self.assertFalse(ad.is_published_at(now + timedelta(minutes=2)))

    def test_publication_window_must_end_after_it_starts(self):
        now = timezone.now()
        ad = Ad(
            title="Invalid",
            is_published=True,
            published_at=now,
            unpublished_at=now,
        )

        with self.assertRaises(ValidationError):
            ad.full_clean()


@override_settings(MEDIA_ROOT=Path("/tmp/wasla_test_media"))
class StoreApiTests(APITestCase):
    def setUp(self):
        translation.deactivate()
        self.addCleanup(translation.deactivate)
        self.brand = Brand.objects.create(title="Wasla", is_published=True)
        self.store = Store.objects.create(title="Main Store", is_published=True)

    @staticmethod
    def image(name="image.jpg"):
        return ContentFile(b"file_content", name=name)

    def test_staff_can_modify_drafts_with_change_permission_only(self):
        from django.contrib.auth.models import Permission

        staff = get_user_model().objects.create_user(
            phone="01099990001",
            full_name="Catalog editor",
            password="StrongPass!123",
            is_staff=True,
            is_active=True,
        )
        draft = Brand.objects.create(title="Draft")
        staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="catalog", codename="change_brand"
            )
        )
        self.client.force_authenticate(staff)
        url = reverse("brands-detail", args=[draft.pk])
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)
        response = self.client.patch(url, {"title": "Updated draft"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        draft.refresh_from_db()
        self.assertEqual(draft.title, "Updated draft")
        self.assertEqual(self.client.delete(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_ads_endpoint_returns_ads(self):
        Ad.objects.create(
            title="Natural Beauty",
            subtitle="Discover selected products",
            image=self.image("active.jpg"),
            is_published=True,
        )
        Ad.objects.create(
            title="Summer Sale",
            image=self.image("sale.jpg"),
            is_published=True,
        )

        response = self.client.get(reverse("ads-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], status.HTTP_200_OK)
        self.assertEqual(response.data["message"], "Success")
        self.assertEqual(response.data["errors"], {})
        self.assertEqual(response.data["pagination"]["count"], 2)
        self.assertEqual(response.data["data"][0]["title"], "Natural Beauty")
        self.assertEqual(
            set(response.data["data"][0].keys()),
            {
                "id",
                "title",
                "subtitle",
                "image",
                "destination_url",
                "is_published",
                "published_at",
                "unpublished_at",
                "placement",
                "position",
            },
        )

    def test_guest_token_cannot_write_admin_catalog_resources(self):
        guest = GuestUser.objects.create(session_key="guest-catalog-token")

        response = self.client.post(
            reverse("ads-list"),
            {"title": "Blocked Ad"},
            HTTP_X_GUEST_TOKEN=guest.session_key,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Ad.objects.filter(title="Blocked Ad").exists())

    def test_category_endpoint_exposes_parent(self):
        parent = create_category(
            title="Beauty",
            image=self.image("parent.jpg"),
            is_published=True,
        )
        create_category(
            title="Skin Care",
            image=self.image("child.jpg"),
            parent=parent,
            is_published=True,
        )

        response = self.client.get(reverse("categories-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        child = next(
            item for item in response.data["data"] if item["title"] == "Skin Care"
        )
        self.assertEqual(child["parent"], parent.id)

    def test_products_endpoint_uses_default_price_not_legacy_price(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Cleanser",
            image=self.image("product.jpg"),
            description="Gentle daily cleanser",
            default_price="150.00",
            stock_quantity=10,
            is_published=True,
            is_newest=True,
            is_best_seller=True,
        )

        response = self.client.get(reverse("products-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        product = response.data["data"][0]
        self.assertEqual(product["default_price"], Decimal("150.00"))
        self.assertIsNone(product["compare_at_price"])
        self.assertEqual(product["discount_percentage"], 0)
        self.assertTrue(product["is_newest"])
        self.assertTrue(product["is_best_seller"])
        self.assertNotIn("price", product)

    def test_products_endpoint_returns_compare_price_and_discount_percentage(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Cleanser",
            image=self.image("product.jpg"),
            description="Gentle daily cleanser",
            default_price="150.00",
            compare_at_price="200.00",
            is_published=True,
        )

        response = self.client.get(reverse("products-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        product = response.data["data"][0]
        self.assertEqual(product["default_price"], Decimal("150.00"))
        self.assertEqual(product["compare_at_price"], Decimal("200.00"))
        self.assertEqual(product["discount_percentage"], 25)

    def test_product_serializer_rejects_compare_price_not_above_default_price(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        serializer = ProductSerializer(
            data={
                "store_id": self.store.id,
                "category_id": category.id,
                "brand_id": self.brand.id,
                "title": "Cleanser",
                "description": "Gentle daily cleanser",
                "default_price": "150.00",
                "compare_at_price": "150.00",
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("compare_at_price", serializer.errors)

    def test_product_database_rejects_compare_price_not_above_default_price(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Product.objects.create(
                    store=self.store,
                    category=category,
                    brand=self.brand,
                    title="Cleanser",
                    description="Gentle daily cleanser",
                    default_price="150.00",
                    compare_at_price="100.00",
                )

    def test_product_database_rejects_negative_default_price(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Product.objects.create(
                    store=self.store,
                    category=category,
                    brand=self.brand,
                    title="Cleanser",
                    description="Gentle daily cleanser",
                    default_price="-1.00",
                )

    def test_products_endpoint_cannot_disable_pagination(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Cleanser",
            image=self.image("product.jpg"),
            description="Gentle daily cleanser",
            default_price="150.00",
            is_published=True,
        )

        response = self.client.get(reverse("products-list"), {"is_paginated": "false"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsInstance(response.data["data"], list)
        self.assertIsNotNone(response.data["pagination"])
        self.assertEqual(response.data["data"][0]["title"], "Cleanser")

    def test_products_endpoint_fetches_categories_and_images_in_fixed_queries(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        for index in range(5):
            Product.objects.create(
                store=self.store,
                category=category,
                brand=self.brand,
                title=f"Product {index}",
                image=self.image(f"product-{index}.jpg"),
                description="Product description",
                default_price="150.00",
                is_published=True,
            )

        with self.assertNumQueries(3):
            response = self.client.get(reverse("products-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 5)

    def test_products_endpoint_returns_additional_images(self):
        category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        product = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Cleanser",
            image=self.image("primary-product.jpg"),
            description="Gentle daily cleanser",
            default_price="150.00",
            is_published=True,
        )
        first_image = ProductImage.objects.create(
            product=product,
            image=self.image("additional-product-front.jpg"),
        )
        second_image = ProductImage.objects.create(
            product=product,
            image=self.image("additional-product-back.jpg"),
        )

        response = self.client.get(reverse("products-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        serialized_product = response.data["data"][0]
        self.assertIn("primary-product", serialized_product["image"])
        self.assertEqual(
            [image["id"] for image in serialized_product["images"]],
            [first_image.id, second_image.id],
        )
        self.assertIn(
            "additional-product-front",
            serialized_product["images"][0]["image"],
        )
        self.assertIn(
            "additional-product-back",
            serialized_product["images"][1]["image"],
        )

    def test_ads_list_returns_all_translations_when_requested(self):
        Ad.objects.create(
            title_en="Natural Beauty",
            title_ar="الجمال الطبيعي",
            subtitle_en="Discover selected products",
            subtitle_ar="اكتشف المنتجات المختارة",
            image=self.image("translated-ad.jpg"),
            is_published=True,
        )

        response = self.client.get(
            reverse("ads-list"),
            HTTP_ACCEPT_LANGUAGE="all",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ad = response.data["data"][0]
        self.assertEqual(ad["title"], "Natural Beauty")
        self.assertEqual(ad["subtitle"], "Discover selected products")
        self.assertEqual(ad["title_en"], "Natural Beauty")
        self.assertEqual(ad["title_ar"], "الجمال الطبيعي")
        self.assertEqual(ad["subtitle_en"], "Discover selected products")
        self.assertEqual(ad["subtitle_ar"], "اكتشف المنتجات المختارة")

    def test_all_language_header_only_changes_list_responses(self):
        ad = Ad.objects.create(
            title_en="Natural Beauty",
            title_ar="الجمال الطبيعي",
            subtitle_en="Discover selected products",
            subtitle_ar="اكتشف المنتجات المختارة",
            image=self.image("translated-ad.jpg"),
            is_published=True,
        )

        response = self.client.get(
            reverse("ads-detail", args=[ad.id]),
            HTTP_ACCEPT_LANGUAGE="all",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("title_en", response.data["data"])
        self.assertNotIn("title_ar", response.data["data"])

    def test_categories_list_returns_all_translations_when_requested(self):
        create_category(
            title_en="Beauty",
            title_ar="الجمال",
            image=self.image("translated-category.jpg"),
            is_published=True,
        )

        response = self.client.get(
            reverse("categories-list"),
            HTTP_ACCEPT_LANGUAGE="all",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        category = response.data["data"][0]
        self.assertEqual(category["title_en"], "Beauty")
        self.assertEqual(category["title_ar"], "الجمال")

    def test_products_list_returns_all_translations_when_requested(self):
        category = create_category(
            title_en="Beauty",
            title_ar="الجمال",
            image=self.image("translated-category.jpg"),
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title_en="Cleanser",
            title_ar="غسول",
            description_en="Gentle daily cleanser",
            description_ar="غسول يومي لطيف",
            image=self.image("translated-product.jpg"),
            default_price="150.00",
            is_published=True,
        )

        response = self.client.get(
            reverse("products-list"),
            HTTP_ACCEPT_LANGUAGE="all",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        product = response.data["data"][0]
        self.assertEqual(product["title"], "Cleanser")
        self.assertEqual(product["description"], "Gentle daily cleanser")
        self.assertEqual(product["title_en"], "Cleanser")
        self.assertEqual(product["title_ar"], "غسول")
        self.assertEqual(product["description_en"], "Gentle daily cleanser")
        self.assertEqual(product["description_ar"], "غسول يومي لطيف")
        self.assertEqual(product["category_id"], category.id)
        self.assertNotIn("category", product)

    def test_product_title_filter_matches_arabic_with_english_response(self):
        category = create_category(
            title_en="Beauty",
            title_ar="الجمال",
            image=self.image("filter-category.jpg"),
            is_published=True,
        )
        product = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title_en="Cleanser",
            title_ar="غسول",
            description_en="Gentle daily cleanser",
            description_ar="غسول يومي لطيف",
            image=self.image("filter-product.jpg"),
            default_price="150.00",
            is_published=True,
        )

        response = self.client.get(
            reverse("products-list"),
            {"title": "غسول"},
            HTTP_ACCEPT_LANGUAGE="en",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 1)
        self.assertEqual(response.data["data"][0]["id"], product.id)
        self.assertEqual(response.data["data"][0]["title"], "Cleanser")

    def test_product_title_filter_matches_english_with_arabic_response(self):
        category = create_category(
            title_en="Beauty",
            title_ar="الجمال",
            image=self.image("filter-category.jpg"),
            is_published=True,
        )
        product = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title_en="Cleanser",
            title_ar="غسول",
            description_en="Gentle daily cleanser",
            description_ar="غسول يومي لطيف",
            image=self.image("filter-product.jpg"),
            default_price="150.00",
            is_published=True,
        )

        response = self.client.get(
            reverse("products-list"),
            {"title": "clean"},
            HTTP_ACCEPT_LANGUAGE="ar",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 1)
        self.assertEqual(response.data["data"][0]["id"], product.id)
        self.assertEqual(response.data["data"][0]["title"], "غسول")

    def test_category_title_filter_matches_arabic_with_all_languages_response(self):
        category = create_category(
            title_en="Beauty",
            title_ar="الجمال",
            image=self.image("filter-category.jpg"),
            is_published=True,
        )
        product = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title_en="Cleanser",
            title_ar="غسول",
            description_en="Gentle daily cleanser",
            description_ar="غسول يومي لطيف",
            image=self.image("filter-product.jpg"),
            default_price="150.00",
            is_published=True,
        )

        response = self.client.get(
            reverse("products-list"),
            {"category_title": "الجمال"},
            HTTP_ACCEPT_LANGUAGE="all",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 1)
        self.assertEqual(response.data["data"][0]["id"], product.id)
        self.assertEqual(response.data["data"][0]["title_en"], "Cleanser")
        self.assertEqual(response.data["data"][0]["title_ar"], "غسول")

    def test_public_catalog_hides_inactive_and_draft_records(self):
        active_category = create_category(title="Active Category", is_published=True)
        visible = Product.objects.create(
            store=self.store,
            category=active_category,
            brand=self.brand,
            title="Visible Product",
            description="Visible",
            default_price="100.00",
            sku="VISIBLE-1",
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=active_category,
            brand=self.brand,
            title="Draft Product",
            description="Draft",
            default_price="100.00",
            sku="DRAFT-1",
            is_published=False,
        )
        inactive_category = create_category(
            title="Inactive Category", is_published=False
        )
        Product.objects.create(
            store=self.store,
            category=inactive_category,
            brand=self.brand,
            title="Inactive Product",
            description="Inactive",
            default_price="100.00",
            sku="INACTIVE-1",
            is_published=True,
        )

        response = self.client.get(reverse("products-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 1)
        self.assertEqual(response.data["data"][0]["id"], visible.id)

    def test_ads_endpoint_returns_only_current_published_ads(self):
        now = timezone.now()
        current = Ad.objects.create(title="Current", is_published=True)
        Ad.objects.create(title="Unpublished", is_published=False)
        Ad.objects.create(
            title="Future",
            is_published=True,
            published_at=now + timedelta(days=1),
        )
        Ad.objects.create(
            title="Expired",
            is_published=True,
            unpublished_at=now - timedelta(seconds=1),
        )

        response = self.client.get(reverse("ads-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 1)
        self.assertEqual(response.data["data"][0]["id"], current.id)

    def test_product_filters_support_price_stock_sort_and_identifier_query(self):
        category = create_category(title="Beauty", is_published=True)
        first = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="First",
            description="First product",
            default_price="100.00",
            stock_quantity=2,
            sku="SKU-FIRST",
            barcode="622100000001",
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Second",
            description="Second product",
            default_price="200.00",
            stock_quantity=0,
            sku="SKU-SECOND",
            is_published=True,
        )

        identifier_response = self.client.get(
            reverse("products-list"), {"q": "622100000001"}
        )
        filtered_response = self.client.get(
            reverse("products-list"),
            {"min_price": "50", "max_price": "150", "in_stock": "true"},
        )

        self.assertEqual(identifier_response.data["pagination"]["count"], 1)
        self.assertEqual(identifier_response.data["data"][0]["id"], first.id)
        self.assertEqual(filtered_response.data["pagination"]["count"], 1)
        self.assertEqual(filtered_response.data["data"][0]["id"], first.id)

    def test_in_stock_filter_uses_unreserved_inventory(self):
        category = create_category(title="Beauty", is_published=True)
        reserved = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Reserved",
            description="Fully reserved",
            default_price="100.00",
            stock_quantity=2,
            reserved_quantity=2,
            is_published=True,
        )
        available = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Available",
            description="One available",
            default_price="100.00",
            stock_quantity=2,
            reserved_quantity=1,
            is_published=True,
        )

        in_stock = self.client.get(reverse("products-list"), {"in_stock": "true"})
        out_of_stock = self.client.get(reverse("products-list"), {"in_stock": "false"})

        self.assertEqual([item["id"] for item in in_stock.data["data"]], [available.id])
        self.assertEqual(
            [item["id"] for item in out_of_stock.data["data"]], [reserved.id]
        )

    def test_product_serializer_rejects_stock_below_reserved_quantity(self):
        category = create_category(title="Beauty", is_published=True)
        product = Product.objects.create(
            store=self.store,
            category=category,
            brand=self.brand,
            title="Reserved",
            description="Reserved inventory",
            default_price="100.00",
            stock_quantity=3,
            reserved_quantity=2,
        )
        serializer = ProductSerializer(
            product,
            data={"stock_quantity": 1},
            partial=True,
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("stock_quantity", serializer.errors)

    def test_product_cannot_be_published_without_sku(self):
        category = create_category(title="Beauty")
        serializer = ProductSerializer(
            data={
                "store_id": self.store.id,
                "category_id": category.id,
                "brand_id": self.brand.id,
                "title": "Cleanser",
                "description": "Gentle daily cleanser",
                "default_price": "150.00",
                "is_published": True,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("sku", serializer.errors)

    def test_blank_sku_and_barcode_are_stored_as_null_for_drafts(self):
        category = create_category(title="Beauty")

        for title in ("Cleanser", "Toner"):
            serializer = ProductSerializer(
                data={
                    "store_id": self.store.id,
                    "category_id": category.id,
                    "brand_id": self.brand.id,
                    "title": title,
                    "description": "Draft product",
                    "default_price": "150.00",
                    "sku": "   ",
                    "barcode": "  ",
                    "is_published": False,
                }
            )
            self.assertTrue(serializer.is_valid(), serializer.errors)
            product = serializer.save()
            self.assertIsNone(product.sku)
            self.assertIsNone(product.barcode)

    def test_staff_without_model_permission_cannot_write_catalog(self):
        staff = get_user_model().objects.create_user(
            phone="+201000000120",
            email="limited-staff@example.com",
            full_name="Limited Staff",
            password="NileBridgePass123!",
            is_active=True,
            is_staff=True,
        )
        token = RefreshToken.for_user(staff)

        response = self.client.post(
            reverse("brands-list"),
            {"title": "Blocked Brand"},
            HTTP_AUTHORIZATION=f"Bearer {token.access_token}",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Brand.objects.filter(title="Blocked Brand").exists())


@override_settings(MEDIA_ROOT=Path("/tmp/wasla_test_media"))
class StoreAdminSearchTests(TestCase):
    @staticmethod
    def image(name="image.jpg"):
        return ContentFile(b"file_content", name=name)

    def setUp(self):
        self.request = RequestFactory().get("/admin/")
        self.brand = Brand.objects.create(title="Wasla")
        self.store = Store.objects.create(title="Main Store")
        self.ad = Ad.objects.create(
            title_en="Natural Beauty",
            title_ar="الجمال الطبيعي",
            subtitle_en="Discover selected products",
            subtitle_ar="اكتشف المنتجات المختارة",
            image=self.image("admin-ad.jpg"),
        )
        self.category = create_category(
            title_en="Beauty",
            title_ar="الجمال",
            image=self.image("admin-category.jpg"),
        )
        self.product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title_en="Cleanser",
            title_ar="غسول",
            description_en="Gentle daily cleanser",
            description_ar="غسول يومي لطيف",
            image=self.image("admin-product.jpg"),
            default_price="150.00",
        )
        self.user = get_user_model().objects.create_user(
            phone="+201000000111",
            email="admin-search@example.com",
            full_name="Admin Search User",
            password="NileBridgePass123!",
            is_active=True,
        )
        self.review = ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=5,
            description="Excellent product.",
        )

    def search(self, admin_class, model, term):
        model_admin = admin_class(model, admin.site)
        queryset, _ = model_admin.get_search_results(
            self.request,
            model.objects.all(),
            term,
        )
        return queryset

    def test_ad_admin_searches_arabic_subtitle(self):
        queryset = self.search(AdAdmin, Ad, "اكتشف")

        self.assertQuerySetEqual(queryset, [self.ad], ordered=False)

    def test_brand_admin_searches_arabic_title(self):
        self.brand.title_en = "Luma"
        self.brand.title_ar = "لوما"
        self.brand.save()

        queryset = self.search(BrandAdmin, Brand, "لوما")

        self.assertQuerySetEqual(queryset, [self.brand], ordered=False)

    def test_store_admin_searches_arabic_title(self):
        self.store.title_en = "Luma"
        self.store.title_ar = "لوما"
        self.store.save()

        queryset = self.search(StoreAdmin, Store, "لوما")

        self.assertQuerySetEqual(queryset, [self.store], ordered=False)

    def test_category_admin_searches_arabic_title(self):
        queryset = self.search(CategoryAdmin, Category, "الجمال")

        self.assertQuerySetEqual(queryset, [self.category], ordered=False)

    def test_product_admin_searches_arabic_description(self):
        queryset = self.search(ProductAdmin, Product, "لطيف")

        self.assertQuerySetEqual(queryset, [self.product], ordered=False)

    def test_review_admin_searches_arabic_product_title(self):
        queryset = self.search(ProductReviewAdmin, ProductReview, "غسول")

        self.assertQuerySetEqual(queryset, [self.review], ordered=False)


class ProductAdminFormTests(TestCase):
    def test_save_preserves_both_translations_when_arabic_is_active(self):
        brand = Brand.objects.create(title_en="Wasla", title_ar="وصلة")
        store = Store.objects.create(
            title_en="Main Store",
            title_ar="المتجر الرئيسي",
        )
        category = create_category(
            title_en="Beauty",
            title_ar="الجمال",
        )

        with translation.override("ar"):
            form = ProductAdminForm(
                data={
                    "title_en": "Cleanser",
                    "title_ar": "غسول",
                    "description_en": "Gentle daily cleanser",
                    "description_ar": "غسول يومي لطيف",
                    "store": store.pk,
                    "category": category.pk,
                    "brand": brand.pk,
                    "default_price": "150.00",
                    "compare_at_price": "",
                    "stock_quantity": "10",
                    "sku": "",
                    "barcode": "",
                    "is_published": "",
                    "is_newest": "",
                    "is_best_seller": "",
                }
            )
            self.assertTrue(form.is_valid(), form.errors)
            product = form.save()

        product.refresh_from_db()
        self.assertEqual(product.title_en, "Cleanser")
        self.assertEqual(product.title_ar, "غسول")
        self.assertEqual(product.description_en, "Gentle daily cleanser")
        self.assertEqual(product.description_ar, "غسول يومي لطيف")

    def test_blank_sku_is_stored_as_null_so_several_drafts_can_skip_it(self):
        brand = Brand.objects.create(title_en="Wasla")
        store = Store.objects.create(title_en="Main Store")
        category = create_category(title_en="Beauty")

        for title in ("Cleanser", "Toner"):
            form = ProductAdminForm(
                data={
                    "title_en": title,
                    "title_ar": title,
                    "description_en": "Draft product",
                    "description_ar": "منتج مسودة",
                    "store": store.pk,
                    "category": category.pk,
                    "brand": brand.pk,
                    "default_price": "150.00",
                    "compare_at_price": "",
                    "stock_quantity": "10",
                    "sku": "",
                    "barcode": "",
                    "is_published": "",
                    "is_newest": "",
                    "is_best_seller": "",
                }
            )
            self.assertTrue(form.is_valid(), form.errors)
            product = form.save()
            self.assertIsNone(product.sku)
            self.assertIsNone(product.barcode)

    def test_add_product_page_renders_brand_selector(self):
        brand = Brand.objects.create(title_en="Wasla Brand", title_ar="وصلة")
        admin_user = get_user_model().objects.create_superuser(
            phone="+201000000222",
            email="product-admin@example.com",
            full_name="Product Admin",
            password="NileBridgePass123!",
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse("admin:catalog_product_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="brand"')
        self.assertContains(response, f'<option value="{brand.pk}">Wasla Brand')

    def _category_tree(self):
        skin = Category.objects.create(title_en="Skin Care")
        cleansers = Category.objects.create(parent=skin, title_en="Cleansers")
        hair = Category.objects.create(title_en="Hair Care")
        return skin, cleansers, hair

    def _form_data(self, category, brand):
        store, _ = Store.objects.get_or_create(title_en="Main Store")
        return {
            "store": store.pk,
            "title_en": "Cleanser",
            "title_ar": "غسول",
            "description_en": "Gentle daily cleanser",
            "description_ar": "غسول يومي لطيف",
            "category": category.pk,
            "brand": brand.pk,
            "default_price": "150.00",
            "compare_at_price": "",
            "stock_quantity": "10",
            "sku": "",
            "barcode": "",
            "is_published": "",
            "is_newest": "",
            "is_best_seller": "",
        }

    def test_category_with_subcategories_cannot_be_selected(self):
        brand = Brand.objects.create(title_en="Wasla")
        skin, cleansers, hair = self._category_tree()

        parent_form = ProductAdminForm(data=self._form_data(skin, brand))
        leaf_form = ProductAdminForm(data=self._form_data(cleansers, brand))
        childless_root_form = ProductAdminForm(data=self._form_data(hair, brand))

        self.assertFalse(parent_form.is_valid())
        self.assertEqual(
            parent_form.errors["category"],
            ["Choose a subcategory of Skin Care."],
        )
        self.assertTrue(leaf_form.is_valid(), leaf_form.errors)
        self.assertTrue(childless_root_form.is_valid(), childless_root_form.errors)

    def test_category_tree_is_alphabetical_with_children_after_parents(self):
        skin, cleansers, hair = self._category_tree()

        tree = ProductAdminForm().category_tree()

        self.assertEqual(
            tree,
            [
                {"id": hair.pk, "parent": None, "title": "Hair Care"},
                {"id": skin.pk, "parent": None, "title": "Skin Care"},
                {"id": cleansers.pk, "parent": skin.pk, "title": "Cleansers"},
            ],
        )


@override_settings(MEDIA_ROOT=Path("/tmp/wasla_test_media"))
class ProductReviewApiTests(APITestCase):
    @staticmethod
    def image(name="image.jpg"):
        return ContentFile(b"file_content", name=name)

    def setUp(self):
        self.user_model = get_user_model()
        self.brand = Brand.objects.create(title="Wasla", is_published=True)
        self.store = Store.objects.create(title="Main Store", is_published=True)
        self.category = create_category(
            title="Beauty",
            image=self.image("category.jpg"),
            is_published=True,
        )
        self.product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Cleanser",
            image=self.image("product.jpg"),
            description="Gentle daily cleanser",
            default_price="150.00",
            is_published=True,
        )
        self.user = self.user_model.objects.create_user(
            phone="+201000000101",
            email="reviewer@example.com",
            full_name="Review User",
            password="NileBridgePass123!",
            is_active=True,
        )

    def auth_headers(self, user=None):
        token = RefreshToken.for_user(user or self.user)
        return {"HTTP_AUTHORIZATION": f"Bearer {token.access_token}"}

    def record_purchase(
        self, user=None, product=None, order_status=Order.Status.DELIVERED
    ):
        user = user or self.user
        product = product or self.product
        area, _ = DeliveryArea.objects.get_or_create(
            name="Cairo", defaults={"delivery_fee": Decimal("0.00")}
        )
        address = Address.objects.create(
            user=user,
            recipient_name=user.full_name,
            phone=user.phone,
            area=area,
            address_line="Test address",
        )
        totals = {
            "subtotal": product.default_price,
            "delivery_fee": Decimal("0.00"),
            "tax": Decimal("0.00"),
            "total": product.default_price,
        }
        quote = CheckoutQuote.objects.create(
            user=user,
            address=address,
            cart_version=1,
            items_snapshot=[],
            expires_at=timezone.now() + timedelta(minutes=15),
            **totals,
        )
        order = Order.objects.create(
            user=user,
            quote=quote,
            status=order_status,
            address_snapshot={},
            idempotency_key=str(quote.pk),
            **totals,
        )
        OrderItem.objects.create(
            order=order,
            product=product,
            title_snapshot=product.title,
            unit_price=product.default_price,
            quantity=1,
            line_total=product.default_price,
        )
        return order

    def post_review(self, **extra):
        return self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.pk,
                "rating": 5,
                "description": "Excellent product.",
                **extra,
            },
            **self.auth_headers(),
            format="json",
        )

    def test_authenticated_purchaser_can_create_product_review(self):
        self.record_purchase()
        response = self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.id,
                "rating": 5,
                "description": "Excellent product.",
            },
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ProductReview.objects.count(), 1)
        self.assertEqual(response.data["data"]["product"], self.product.id)
        self.assertEqual(response.data["data"]["user_id"], self.user.pk)
        self.assertEqual(response.data["data"]["user_full_name"], self.user.full_name)
        self.assertEqual(response.data["data"]["reviewer_name"], self.user.full_name)
        self.assertIsNone(response.data["data"]["user_image"])
        self.assertEqual(ProductReview.objects.get().user, self.user)
        self.assertEqual(response.data["data"]["rating"], 5)
        self.assertIn("created_at", response.data["data"])
        self.assertIn("updated_at", response.data["data"])

    def test_reviews_require_authentication_and_return_reviewer_identity(self):
        ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )

        for url in (
            reverse("reviews-list"),
            reverse("reviews-detail", args=[ProductReview.objects.get().pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED
                )
                guest = GuestUser.objects.create(session_key=f"guest-{len(url)}")
                self.assertEqual(
                    self.client.get(
                        url, HTTP_X_GUEST_TOKEN=guest.session_key
                    ).status_code,
                    status.HTTP_403_FORBIDDEN,
                )

        response = self.client.get(reverse("reviews-list"), **self.auth_headers())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        review = response.data["data"][0]
        self.assertEqual(review["rating"], 4)
        self.assertEqual(review["user_id"], self.user.pk)
        self.assertEqual(review["user_full_name"], self.user.full_name)
        self.assertEqual(review["reviewer_name"], self.user.full_name)
        self.assertIsNone(review["user_image"])
        self.assertNotIn("email", review)
        self.assertNotIn("phone", review)
        self.assertEqual(response.data["pagination"]["count"], 1)

    def test_reviews_return_current_reviewer_image(self):
        review = ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=5,
            description="Good product.",
        )
        self.user.image = "users/reviewer.png"
        self.user.save(update_fields=["image"])
        other_user = self.user_model.objects.create_user(
            phone="+201000000107", full_name="Reader", is_active=True
        )
        other_user.image = "users/reader.png"
        other_user.save(update_fields=["image"])

        response = self.client.get(
            reverse("reviews-list"), **self.auth_headers(other_user)
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["data"][0]["user_image"],
            "http://testserver/media/users/reviewer.png",
        )
        self.user.image = "users/reviewer-new.png"
        self.user.save(update_fields=["image"])
        detail = self.client.get(
            reverse("reviews-detail", args=[review.pk]), **self.auth_headers(other_user)
        )
        self.assertEqual(
            detail.data["data"]["user_image"],
            "http://testserver/media/users/reviewer-new.png",
        )

    def test_authenticated_reviews_are_not_scoped_to_request_user(self):
        other_user = self.user_model.objects.create_user(
            phone="+201000000103",
            email="private-reviewer@example.com",
            full_name="Private Review User",
            password="NileBridgePass123!",
            is_active=True,
        )
        other_product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Moisturizer",
            description="Daily moisturizer",
            default_price="200.00",
            is_published=True,
        )
        ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )
        ProductReview.objects.create(
            product=other_product,
            user=other_user,
            rating=5,
            description="Excellent product.",
        )

        response = self.client.get(
            reverse("reviews-list"),
            {"user": self.user.id},
            **self.auth_headers(),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["pagination"]["count"], 2)

    def test_guest_user_cannot_create_product_review(self):
        response = self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.id,
                "rating": 5,
                "description": "Excellent product.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_guest_token_cannot_create_product_review(self):
        guest = GuestUser.objects.create(session_key="review-guest")
        response = self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.pk,
                "rating": 5,
                "description": "Guest review.",
            },
            HTTP_X_GUEST_TOKEN=guest.session_key,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(ProductReview.objects.exists())

    def test_user_without_purchase_cannot_create_review(self):
        response = self.post_review()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product_id", response.data["errors"])
        self.assertFalse(ProductReview.objects.exists())

    def test_undelivered_and_cancelled_orders_do_not_qualify(self):
        for order_status in Order.Status.values:
            if order_status == Order.Status.DELIVERED:
                continue
            with self.subTest(order_status=order_status):
                self.record_purchase(order_status=order_status)
                response = self.post_review()
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn("product_id", response.data["errors"])
                self.assertFalse(ProductReview.objects.exists())

    def test_other_customer_purchase_cannot_be_used_to_create_review(self):
        other_user = self.user_model.objects.create_user(
            phone="+201000000105", full_name="Other Customer", is_active=True
        )
        self.record_purchase(user=other_user)
        response = self.post_review(user_id=other_user.pk, user=other_user.pk)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ProductReview.objects.exists())

    def test_purchase_of_different_product_does_not_qualify(self):
        other_product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Moisturizer",
            default_price=Decimal("200.00"),
            is_published=True,
        )
        self.record_purchase(product=other_product)
        response = self.post_review()
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ProductReview.objects.exists())

    def test_reviewer_identity_cannot_be_spoofed(self):
        other_user = self.user_model.objects.create_user(
            phone="+201000000106", full_name="Other Customer", is_active=True
        )
        self.record_purchase()
        response = self.post_review(
            user_id=other_user.pk,
            user=other_user.pk,
            user_full_name=other_user.full_name,
            reviewer_name=other_user.full_name,
            user_image="https://example.com/fake.png",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["data"]["user_image"])
        self.assertEqual(response.data["data"]["user_id"], self.user.pk)
        self.assertEqual(response.data["data"]["user_full_name"], self.user.full_name)
        self.assertEqual(ProductReview.objects.get().user, self.user)

    def test_unpublished_product_cannot_be_reviewed(self):
        self.product.is_published = False
        self.product.save(update_fields=["is_published"])

        response = self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.id,
                "rating": 5,
                "description": "Hidden product.",
            },
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product_id", response.data["errors"])

    def test_product_review_rating_must_be_between_one_and_five(self):
        response = self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.id,
                "rating": 6,
                "description": "Invalid rating.",
            },
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("rating", response.data["errors"])

    def test_database_rejects_review_rating_outside_supported_range(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductReview.objects.create(
                    product=self.product,
                    user=self.user,
                    rating=6,
                    description="Invalid rating.",
                )

    def test_user_cannot_review_same_product_twice(self):
        ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )

        response = self.client.post(
            reverse("reviews-list"),
            {
                "product_id": self.product.id,
                "rating": 5,
                "description": "Second review.",
            },
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product_id", response.data["errors"])

    def test_duplicate_review_race_returns_conflict_instead_of_server_error(self):
        self.record_purchase()
        ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )

        with patch("apps.catalog.serializers.ProductReview.objects.filter") as reviews:
            reviews.return_value.exists.return_value = False
            response = self.client.post(
                reverse("reviews-list"),
                {
                    "product_id": self.product.id,
                    "rating": 5,
                    "description": "Second review.",
                },
                **self.auth_headers(),
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("product_id", response.data["errors"])
        self.assertEqual(ProductReview.objects.count(), 1)

    def test_only_review_owner_can_update_review(self):
        other_user = self.user_model.objects.create_user(
            phone="+201000000102",
            email="other-reviewer@example.com",
            full_name="Other Review User",
            password="NileBridgePass123!",
            is_active=True,
        )
        review = ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )

        response = self.client.patch(
            reverse("reviews-detail", args=[review.id]),
            {"description": "Trying to edit another user review."},
            **self.auth_headers(other_user),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        response = self.client.patch(
            reverse("reviews-detail", args=[review.id]),
            {"description": "Updated review."},
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["description"], "Updated review.")

    def test_review_update_is_rejected_when_product_is_no_longer_available(self):
        review = ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )
        self.product.is_published = False
        self.product.save(update_fields=["is_published", "updated_at"])
        admin = self.user_model.objects.create_superuser(
            phone="+201000000199",
            email="review-admin@example.com",
            full_name="Review Admin",
            password="NileBridgePass123!",
        )

        response = self.client.patch(
            reverse("reviews-detail", args=[review.id]),
            {"description": "Updated review."},
            **self.auth_headers(admin),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product_id", response.data["errors"])
        review.refresh_from_db()
        self.assertEqual(review.description, "Good product.")

    def test_staff_without_review_permission_cannot_edit_another_users_review(self):
        staff = self.user_model.objects.create_user(
            phone="+201000000104",
            email="limited-review-staff@example.com",
            full_name="Limited Review Staff",
            password="NileBridgePass123!",
            is_active=True,
            is_staff=True,
        )
        review = ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )

        response = self.client.patch(
            reverse("reviews-detail", args=[review.id]),
            {"rating": 1},
            **self.auth_headers(staff),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        review.refresh_from_db()
        self.assertEqual(review.rating, 4)

    def test_review_owner_can_replace_review_without_resubmitting_product(self):
        review = ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=4,
            description="Good product.",
        )

        response = self.client.put(
            reverse("reviews-detail", args=[review.id]),
            {"rating": 5, "description": "Excellent product."},
            **self.auth_headers(),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        review.refresh_from_db()
        self.assertEqual(review.product, self.product)
        self.assertEqual(review.rating, 5)
        self.assertEqual(review.description, "Excellent product.")


class CatalogAlignmentApiTests(APITestCase):
    @staticmethod
    def image(name="image.jpg"):
        return ContentFile(b"file_content", name=name)

    def setUp(self):
        self.user_model = get_user_model()
        self.brand = Brand.objects.create(title="Wasla", is_published=True)
        self.store = Store.objects.create(title="Main Store", is_published=True)
        self.category = create_category(title="Beauty", is_published=True)
        self.product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Cleanser",
            description="Gentle cleanser",
            default_price=Decimal("100.00"),
            stock_quantity=10,
            is_published=True,
        )
        self.user = self.user_model.objects.create_user(
            phone="+201000000201",
            email="catalog-user@example.com",
            full_name="Catalog User",
            password="NileBridgePass123!",
            is_active=True,
        )
        self.other_user = self.user_model.objects.create_user(
            phone="+201000000202",
            email="catalog-other@example.com",
            full_name="Other Catalog User",
            password="NileBridgePass123!",
            is_active=True,
        )

    def test_category_filter_includes_descendants_and_supports_root_and_parent(self):
        child = create_category(
            title="Skincare",
            parent=self.category,
            is_published=True,
        )
        grandchild = create_category(
            title="Serums",
            parent=child,
            is_published=True,
        )
        child_product = Product.objects.create(
            store=self.store,
            category=child,
            brand=self.brand,
            title="Cream",
            default_price=Decimal("50.00"),
            is_published=True,
        )
        grandchild_product = Product.objects.create(
            store=self.store,
            category=grandchild,
            brand=self.brand,
            title="Serum",
            default_price=Decimal("60.00"),
            is_published=True,
        )

        products_response = self.client.get(
            reverse("products-list"), {"category": self.category.pk}
        )
        root_response = self.client.get(reverse("categories-list"), {"root": "true"})
        children_response = self.client.get(
            reverse("categories-list"), {"parent": self.category.pk}
        )

        self.assertEqual(products_response.status_code, status.HTTP_200_OK)
        self.assertEqual(products_response.data["pagination"]["count"], 3)
        self.assertEqual(
            {item["id"] for item in products_response.data["data"]},
            {self.product.pk, child_product.pk, grandchild_product.pk},
        )
        self.assertEqual(
            [item["id"] for item in root_response.data["data"]],
            [self.category.pk],
        )
        self.assertEqual(
            [item["id"] for item in children_response.data["data"]],
            [child.pk],
        )

    def test_multi_category_and_brand_filters_include_descendants(self):
        child = create_category(
            title="Face care", parent=self.category, is_published=True
        )
        child.title_ar = "العناية بالوجه"
        child.save()
        other = create_category(title="Hair care", is_published=True)
        other_brand = Brand.objects.create(
            title_en="Other Brand", title_ar="ماركة أخرى", is_published=True
        )
        first = Product.objects.create(
            store=self.store,
            category=child,
            brand=other_brand,
            title="Cream",
            default_price=Decimal("50.00"),
            is_published=True,
        )
        second = Product.objects.create(
            store=self.store,
            category=other,
            brand=other_brand,
            title="Shampoo",
            default_price=Decimal("60.00"),
            is_published=True,
        )
        Product.objects.create(
            store=self.store,
            category=other,
            brand=other_brand,
            title="Hidden product",
            default_price=Decimal("60.00"),
            is_published=False,
        )
        url = reverse("products-list")
        cases = (
            (
                {"category_title": [self.category.title, "العناية بالوجه"]},
                {self.product.pk, first.pk},
            ),
            (
                {"category_id": [self.category.pk, other.pk, child.pk]},
                {self.product.pk, first.pk, second.pk},
            ),
            (
                {
                    "category": f"{self.category.pk},{other.pk}",
                    "brand_id": other_brand.pk,
                },
                {first.pk, second.pk},
            ),
            (
                {"brand": [self.brand.pk, other_brand.pk]},
                {self.product.pk, first.pk, second.pk},
            ),
            (
                {
                    "brand_title": [self.brand.title, "ماركة أخرى"],
                    "category_title": "Hair care",
                },
                {second.pk},
            ),
            ({"category_title": "Unknown category"}, set()),
        )
        for params, expected in cases:
            with self.subTest(params=params):
                response = self.client.get(url, params, HTTP_ACCEPT_LANGUAGE="en")
                self.assertEqual(
                    response.status_code, status.HTTP_200_OK, response.data
                )
                self.assertEqual(response.data["pagination"]["count"], len(expected))
                self.assertEqual(
                    {item["id"] for item in response.data["data"]}, expected
                )

        for params in ({"category_id": "abc"}, {"brand_id": "1.5"}):
            with self.subTest(params=params):
                response = self.client.get(url, params)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_featured_on_sale_sort_and_related_products(self):
        self.product.is_featured = True
        self.product.compare_at_price = Decimal("130.00")
        self.product.save(
            update_fields=["is_featured", "compare_at_price", "updated_at"]
        )
        other = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Regular",
            default_price=Decimal("40.00"),
            is_published=True,
        )

        on_sale = self.client.get(reverse("products-list"), {"on_sale": "true"})
        featured = self.client.get(reverse("products-list"), {"is_featured": "true"})
        sorted_response = self.client.get(
            reverse("products-list"), {"sort": "featured"}
        )
        related = self.client.get(reverse("products-related", args=[self.product.pk]))

        self.assertEqual(
            [item["id"] for item in on_sale.data["data"]], [self.product.pk]
        )
        self.assertEqual(
            [item["id"] for item in featured.data["data"]], [self.product.pk]
        )
        self.assertEqual(
            [item["id"] for item in sorted_response.data["data"]],
            [self.product.pk, other.pk],
        )
        self.assertEqual(related.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in related.data["data"]], [other.pk])
        self.assertEqual(related.data["pagination"]["count"], 1)

    def test_product_rating_summary_and_reviewer_name(self):
        ProductReview.objects.create(
            product=self.product,
            user=self.user,
            rating=5,
            description="Great product.",
        )

        detail = self.client.get(reverse("products-detail", args=[self.product.pk]))
        self.client.force_authenticate(user=self.user)
        reviews = self.client.get(reverse("reviews-list"), {"product": self.product.pk})

        self.assertEqual(detail.data["data"]["average_rating"], 5.0)
        self.assertEqual(detail.data["data"]["reviews_count"], 1)
        self.assertEqual(reviews.data["data"][0]["reviewer_name"], "Catalog User")

    def test_variant_family_is_exposed_on_parent_and_variant_detail(self):
        variant = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Cleanser 50ml",
            description="Travel size",
            default_price=Decimal("60.00"),
            stock_quantity=5,
            variant_parent=self.product,
            variant_label="50ml",
            is_published=True,
        )

        parent_response = self.client.get(
            reverse("products-detail", args=[self.product.pk])
        )
        variant_response = self.client.get(
            reverse("products-detail", args=[variant.pk])
        )

        self.assertEqual(len(parent_response.data["data"]["variants"]), 2)
        self.assertEqual(
            {
                item["variant_label"]
                for item in parent_response.data["data"]["variants"]
            },
            {"", "50ml"},
        )
        self.assertEqual(
            {item["id"] for item in variant_response.data["data"]["variants"]},
            {self.product.pk, variant.pk},
        )

    def test_variant_parent_must_be_top_level_and_not_self(self):
        variant = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Cleanser 50ml",
            description="Travel size",
            default_price=Decimal("60.00"),
            stock_quantity=5,
            variant_parent=self.product,
            variant_label="50ml",
            is_published=True,
        )
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        self.client.force_authenticate(user=self.user)

        nested = self.client.post(
            reverse("products-list"),
            {
                "store_id": self.store.pk,
                "category_id": self.category.pk,
                "brand_id": self.brand.pk,
                "title": "Nested Variant",
                "description": "Invalid nesting",
                "default_price": "10.00",
                "stock_quantity": 1,
                "variant_parent_id": variant.pk,
            },
            format="json",
        )
        self_parent = self.client.patch(
            reverse("products-detail", args=[self.product.pk]),
            {"variant_parent_id": self.product.pk},
            format="json",
        )

        self.assertEqual(nested.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("variant_parent_id", nested.data["errors"])
        self.assertEqual(self_parent.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("variant_parent_id", self_parent.data["errors"])

    def test_ads_can_be_filtered_by_placement_and_ordered_by_position(self):
        Ad.objects.create(
            title="Banner B",
            image=self.image("banner.jpg"),
            placement=Ad.Placement.HOME_BANNER,
            position=2,
            is_published=True,
        )
        Ad.objects.create(
            title="Hero Second",
            image=self.image("hero2.jpg"),
            placement=Ad.Placement.HOME_HERO,
            position=2,
            is_published=True,
        )
        Ad.objects.create(
            title="Hero First",
            image=self.image("hero1.jpg"),
            placement=Ad.Placement.HOME_HERO,
            position=1,
            is_published=True,
        )

        response = self.client.get(
            reverse("ads-list"), {"placement": Ad.Placement.HOME_HERO}
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["title"] for item in response.data["data"]],
            ["Hero First", "Hero Second"],
        )

    def test_wishlist_requires_auth_is_owner_scoped_and_blocks_duplicates(self):
        url = reverse("wishlist-list")

        anonymous = self.client.post(
            url, {"product_id": self.product.pk}, format="json"
        )
        self.client.force_authenticate(user=self.user)
        first = self.client.post(url, {"product_id": self.product.pk}, format="json")
        duplicate = self.client.post(
            url, {"product_id": self.product.pk}, format="json"
        )

        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(first.data["data"]["product_id"], self.product.pk)
        self.assertNotIn("product", first.data["data"])
        self.assertEqual(duplicate.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(WishlistItem.objects.count(), 1)

        item_id = first.data["data"]["id"]
        self.client.force_authenticate(user=self.other_user)
        other_list = self.client.get(url)
        other_delete = self.client.delete(reverse("wishlist-detail", args=[item_id]))
        self.assertEqual(other_list.data["pagination"]["count"], 0)
        self.assertEqual(other_delete.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(user=self.user)
        delete = self.client.delete(reverse("wishlist-detail", args=[item_id]))
        self.assertEqual(delete.status_code, status.HTTP_204_NO_CONTENT)

    def test_wishlist_rejects_unavailable_product(self):
        self.product.is_published = False
        self.product.save(update_fields=["is_published", "updated_at"])
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            reverse("wishlist-list"),
            {"product_id": self.product.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("product_id", response.data["errors"])

    def test_public_variant_detail_does_not_expose_unpublished_variants(self):
        hidden = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Draft variant",
            default_price=Decimal("50"),
            variant_parent=self.product,
        )
        visible = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Published variant",
            default_price=Decimal("50"),
            variant_parent=self.product,
            is_published=True,
        )
        response = self.client.get(reverse("products-detail", args=[self.product.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {row["id"] for row in response.data["data"]["variants"]}
        self.assertEqual(ids, {self.product.pk, visible.pk})
        self.assertNotIn(hidden.pk, ids)

    def test_product_with_variants_cannot_become_another_variant(self):
        Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Child",
            default_price=Decimal("50"),
            variant_parent=self.product,
        )
        parent = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Another parent",
            default_price=Decimal("50"),
            sku="OTHER",
        )
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        self.product.sku = "PRIMARY"
        self.product.save(update_fields=["sku"])
        self.client.force_authenticate(self.user)
        response = self.client.patch(
            reverse("products-detail", args=[self.product.pk]),
            {"variant_parent_id": parent.pk},
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("variant_parent_id", response.data["errors"])

    def test_normalized_duplicate_sku_is_validation_error(self):
        self.product.sku = "EXISTING"
        self.product.save(update_fields=["sku"])
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        self.client.force_authenticate(self.user)
        response = self.client.post(
            reverse("products-list"),
            {
                "store_id": self.store.pk,
                "category_id": self.category.pk,
                "brand_id": self.brand.pk,
                "title": "New product",
                "description": "Description",
                "sku": "existing",
                "default_price": "10.00",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("sku", response.data["errors"])

    def test_new_product_cannot_be_assigned_to_non_leaf_category(self):
        create_category(title="Child", parent=self.category)
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        self.client.force_authenticate(self.user)
        response = self.client.post(
            reverse("products-list"),
            {
                "store_id": self.store.pk,
                "category_id": self.category.pk,
                "brand_id": self.brand.pk,
                "title": "New",
                "description": "New",
                "default_price": "10.00",
            },
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("category_id", response.data["errors"])

    def test_view_only_staff_can_read_product_admin_detail(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="catalog", codename="view_product"
            )
        )
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("admin:catalog_product_change", args=[self.product.pk])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, self.product.title)
        self.assertNotContains(response, 'name="_save"')
