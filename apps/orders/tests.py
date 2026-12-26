from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone, translation
from rest_framework import status
from rest_framework.test import APITestCase

from apps.accounts.models import Address, GuestUser
from apps.catalog.models import Brand, Category, Product, Store
from apps.core.models import NewsletterSubscriber
from apps.orders.models import Cart, CheckoutQuote, DeliveryArea, Order, PromoCode
from apps.orders.serializers import DeliveryAreaSerializer
from apps.orders.throttles import (
    CartRateThrottle,
    CheckoutRateThrottle,
    OrderTrackingIPThrottle,
    OrderTrackingNumberThrottle,
)

User = get_user_model()


class OrderFeatureTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.brand = Brand.objects.create(title="Wasla", is_published=True)
        self.store = Store.objects.create(title="Main", is_published=True)
        self.category = Category.objects.create(title="Skin", is_published=True)
        self.product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Cleanser",
            description="Gentle cleanser",
            sku="CLN-1",
            default_price=Decimal("100.00"),
            stock_quantity=5,
            is_published=True,
        )
        self.user = User.objects.create_user(
            phone="01000000001",
            email="customer@example.com",
            full_name="Customer",
            password="pass12345",
            is_active=True,
        )
        self.other_user = User.objects.create_user(
            phone="01000000002",
            email="other@example.com",
            full_name="Other",
            password="pass12345",
            is_active=True,
        )
        self.area = DeliveryArea.objects.create(
            name="Cairo", delivery_fee=Decimal("25.00")
        )
        self.address = Address.objects.create(
            user=self.user,
            recipient_name="Customer",
            phone=self.user.phone,
            area=self.area,
            address_line="1 Main Street",
            is_default=True,
        )

    def authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def add_item(self, quantity=1, key=None):
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        return self.client.post(
            reverse("cart-items"),
            {"product_id": self.product.pk, "quantity": quantity},
            format="json",
            **headers,
        )

    def create_quote(self, promo_code=None):
        cart = Cart.objects.get(user=self.user)
        payload = {
            "address_id": self.address.pk,
            "payment_method": "cod",
            "cart_version": cart.version,
        }
        if promo_code:
            payload["promo_code"] = promo_code
        return self.client.post(
            reverse("checkout-quote"),
            payload,
            format="json",
        )

    def confirm_quote(self, quote_id, key="checkout-1"):
        return self.client.post(
            reverse("checkout-confirm"),
            {"quote_id": quote_id},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_guest_cart_uses_guest_token_and_combines_product_lines(self):
        guest = GuestUser.objects.create(session_key="guest-one")
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)

        first = self.add_item(1)
        second = self.add_item(2)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        cart = Cart.objects.get(guest=guest)
        self.assertEqual(cart.items.get().quantity, 3)
        self.assertEqual(second.data["data"]["subtotal"], Decimal("300.00"))

    def guest_checkout_payload(self, guest, **overrides):
        return {
            "cart_version": Cart.objects.get(guest=guest).version,
            "payment_method": "cod",
            "shipping_address": {
                "recipient_name": "Guest Customer",
                "phone": "01000000009",
                "area_id": self.area.pk,
                "address_line": "Guest delivery street",
                "building": "2",
            },
            **overrides,
        }

    def start_guest_checkout(self, session_key="guest-checkout", quantity=1):
        guest = GuestUser.objects.create(session_key=session_key)
        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)
        self.assertEqual(self.add_item(quantity).status_code, status.HTTP_201_CREATED)
        return guest

    def create_guest_quote(self, guest, **overrides):
        response = self.client.post(
            reverse("checkout-quote"),
            self.guest_checkout_payload(guest, **overrides),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response

    def test_guest_checkout_without_an_account_is_atomic_and_idempotent(self):
        guest = self.start_guest_checkout(quantity=2)
        PromoCode.objects.create(code="GUEST10", discount_percent=10)
        billing = {
            "recipient_name": "Guest Billing",
            "phone": "01000000009",
            "area_id": self.area.pk,
            "address_line": "Billing street",
        }
        quote_data = self.create_guest_quote(
            guest,
            promo_code="guest10",
            billing_address=billing,
        ).data["data"]
        quote_id = quote_data["quote_id"]
        self.assertEqual(quote_data["total"], Decimal("205.00"))
        first = self.confirm_quote(quote_id)
        second = self.confirm_quote(quote_id)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["data"]["id"], second.data["data"]["id"])
        order = Order.objects.get()
        self.assertIsNone(order.user_id)
        self.assertEqual(order.guest_id, guest.pk)
        self.assertIsNone(order.quote.address_id)
        self.assertEqual(order.quote.guest_id, guest.pk)
        self.assertEqual(order.total, Decimal("205.00"))
        self.assertEqual(order.address_snapshot["recipient_name"], "Guest Customer")
        self.assertEqual(
            order.billing_address_snapshot["address_line"], "Billing street"
        )
        self.assertIsNone(order.events.get().actor_id)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Address.objects.count(), 1)
        self.assertFalse(Cart.objects.get(guest=guest).items.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 2)
        changed_retry = self.client.post(
            reverse("checkout-confirm"),
            {"quote_id": quote_id, "notes": "changed"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="checkout-1",
        )
        self.assertEqual(changed_retry.status_code, status.HTTP_409_CONFLICT)

    def test_guest_checkout_rejects_missing_or_invalid_address_and_saved_ids(self):
        guest = self.start_guest_checkout()
        payload = self.guest_checkout_payload(guest)
        address = payload.pop("shipping_address")
        for invalid in (
            payload,
            {**payload, "address_id": self.address.pk},
            {**payload, "shipping_address": {**address, "phone": "invalid"}},
            {**payload, "shipping_address": {**address, "area_id": 999999}},
            {**payload, "shipping_address": address, "marketing_email": True},
        ):
            response = self.client.post(
                reverse("checkout-quote"), invalid, format="json"
            )
            self.assertEqual(
                response.status_code, status.HTTP_400_BAD_REQUEST, response.data
            )
        self.area.is_active = False
        self.area.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("checkout-quote"),
            {**payload, "shipping_address": address},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CheckoutQuote.objects.exists())

    def test_guest_contact_and_consent_are_snapshotted_without_creating_an_account(
        self,
    ):
        guest = self.start_guest_checkout()
        quote = self.create_guest_quote(
            guest,
            guest_email="Guest@Example.com",
            marketing_email=True,
            marketing_whatsapp=True,
        ).data["data"]
        self.assertEqual(quote["guest_email"], "guest@example.com")
        self.assertTrue(quote["guest_marketing_email"])
        self.assertTrue(quote["guest_marketing_whatsapp"])
        response = self.confirm_quote(quote["quote_id"])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        order = Order.objects.get(pk=response.data["data"]["id"])
        self.assertEqual(order.guest_email, "guest@example.com")
        self.assertTrue(order.guest_marketing_email)
        self.assertTrue(order.guest_marketing_whatsapp)
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Address.objects.count(), 1)
        self.assertFalse(NewsletterSubscriber.objects.exists())
        self.user.refresh_from_db()
        self.assertFalse(self.user.marketing_email)
        self.assertEqual(response.data["data"]["guest_email"], order.guest_email)
        other = self.start_guest_checkout(session_key="other-contact-guest")
        self.assertNotEqual(other.pk, guest.pk)
        self.assertEqual(
            self.client.get(reverse("orders-detail", args=[order.pk])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_guest_contact_is_optional_and_consent_is_opt_in(self):
        guest = self.start_guest_checkout()
        for invalid in ({"guest_email": "invalid"}, {"marketing_email": True}):
            response = self.client.post(
                reverse("checkout-quote"),
                self.guest_checkout_payload(guest, **invalid),
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CheckoutQuote.objects.exists())
        quote = self.create_guest_quote(guest, guest_email="guest@example.com").data[
            "data"
        ]
        self.assertFalse(quote["guest_marketing_email"])
        self.assertFalse(quote["guest_marketing_whatsapp"])
        whatsapp_only = self.create_guest_quote(guest, marketing_whatsapp=True).data[
            "data"
        ]
        self.assertEqual(whatsapp_only["guest_email"], "")
        self.assertTrue(whatsapp_only["guest_marketing_whatsapp"])
        self.assertFalse(whatsapp_only["guest_marketing_email"])

    def test_registered_checkout_rejects_guest_email(self):
        self.authenticate()
        self.add_item()
        response = self.client.post(
            reverse("checkout-quote"),
            {
                "address_id": self.address.pk,
                "payment_method": "cod",
                "cart_version": Cart.objects.get(user=self.user).version,
                "guest_email": "guest@example.com",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(CheckoutQuote.objects.exists())

    def test_order_tracking_requires_number_and_shipping_phone_and_exposes_no_private_details(
        self,
    ):
        guest = self.start_guest_checkout()
        quote = self.create_guest_quote(guest, guest_email="guest@example.com").data[
            "data"
        ]
        order_data = self.confirm_quote(quote["quote_id"]).data["data"]
        order = Order.objects.get(pk=order_data["id"])
        order.events.update(reason="Private staff note")
        # Full guest access expires, but limited tracking remains available.
        guest.delete()
        self.client.credentials()
        tracking = self.client.post(
            reverse("orders-track"),
            {"number": order_data["number"], "phone": "010-0000-0009"},
            format="json",
        )
        self.assertEqual(tracking.status_code, status.HTTP_200_OK, tracking.data)
        self.assertEqual(tracking["Cache-Control"], "no-store")
        data = tracking.data["data"]
        self.assertEqual(data["status"], Order.Status.CONFIRMED)
        self.assertEqual(data["min_delivery_days"], self.area.min_delivery_days)
        self.assertEqual(data["max_delivery_days"], self.area.max_delivery_days)
        self.assertEqual(
            set(data),
            {
                "number",
                "status",
                "shipping_company",
                "tracking_number",
                "min_delivery_days",
                "max_delivery_days",
                "events",
                "created_at",
                "updated_at",
            },
        )
        self.assertEqual(set(data["events"][0]), {"to_status", "created_at"})
        self.assertEqual(
            self.client.get(reverse("orders-detail", args=[order.pk])).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        incorrect = self.client.post(
            reverse("orders-track"),
            {"number": str(order.number), "phone": self.user.phone},
            format="json",
        )
        unknown = self.client.post(
            reverse("orders-track"),
            {"number": str(uuid4()), "phone": self.user.phone},
            format="json",
        )
        self.assertEqual(incorrect.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(incorrect.data, unknown.data)
        self.assertEqual(
            self.client.post(
                reverse("orders-track"),
                {"number": "bad", "phone": "bad"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_registered_order_tracking_and_number_filter_respect_order_ownership(self):
        self.authenticate()
        self.add_item()
        order_data = self.confirm_quote(
            self.create_quote().data["data"]["quote_id"]
        ).data["data"]
        payload = {"number": order_data["number"], "phone": self.address.phone}
        response = self.client.get(
            reverse("orders-list"), {"number": order_data["number"]}
        )
        self.assertEqual(response.data["pagination"]["count"], 1)
        self.authenticate(self.other_user)
        response = self.client.get(
            reverse("orders-list"), {"number": order_data["number"]}
        )
        self.assertEqual(response.data["pagination"]["count"], 0)
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.post(
                reverse("orders-track"), payload, format="json"
            ).status_code,
            status.HTTP_200_OK,
        )

    @patch.object(
        OrderTrackingIPThrottle, "THROTTLE_RATES", {"order_tracking": "1/minute"}
    )
    def test_tracking_is_throttled_by_ip(self):
        payload = {"number": str(uuid4()), "phone": self.address.phone}
        first = self.client.post(reverse("orders-track"), payload, format="json")
        second = self.client.post(
            reverse("orders-track"), {**payload, "number": str(uuid4())}, format="json"
        )
        self.assertEqual(first.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @patch.object(
        OrderTrackingNumberThrottle, "THROTTLE_RATES", {"order_tracking": "1/minute"}
    )
    def test_tracking_is_throttled_by_order_number_across_ips(self):
        number = uuid4()
        payload = {"number": str(number), "phone": self.address.phone}
        first = self.client.post(
            reverse("orders-track"), payload, format="json", REMOTE_ADDR="192.0.2.1"
        )
        second = self.client.post(
            reverse("orders-track"),
            {**payload, "number": number.hex.upper()},
            format="json",
            REMOTE_ADDR="192.0.2.2",
        )
        self.assertEqual(first.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_guest_checkout_and_order_endpoints_require_valid_owner(self):
        guest = self.start_guest_checkout()
        quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        payload = self.guest_checkout_payload(guest)
        for token in ("", "invalid-token", "expired-token"):
            if token == "expired-token":
                GuestUser.objects.create(
                    session_key=token, expires_at=timezone.now() - timedelta(seconds=1)
                )
            if token:
                self.client.credentials(HTTP_X_GUEST_TOKEN=token)
            else:
                self.client.credentials()
            self.assertEqual(
                self.client.post(
                    reverse("checkout-quote"), payload, format="json"
                ).status_code,
                status.HTTP_401_UNAUTHORIZED,
            )
            self.assertEqual(
                self.confirm_quote(quote_id).status_code, status.HTTP_401_UNAUTHORIZED
            )
            self.assertEqual(
                self.client.get(reverse("orders-list")).status_code,
                status.HTTP_401_UNAUTHORIZED,
            )

    def test_guest_order_isolation_and_owner_cancellation(self):
        guest = self.start_guest_checkout()
        quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        other = self.start_guest_checkout(session_key="other-guest")
        self.assertEqual(
            self.confirm_quote(quote_id).status_code, status.HTTP_404_NOT_FOUND
        )
        other_quote_id = self.create_guest_quote(other).data["data"]["quote_id"]
        other_order = self.confirm_quote(other_quote_id).data["data"]["id"]
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)
        order_id = self.confirm_quote(quote_id).data["data"]["id"]
        self.assertEqual(
            self.client.get(reverse("orders-list")).data["pagination"]["count"], 1
        )
        self.assertEqual(
            self.client.get(reverse("orders-detail", args=[order_id])).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(reverse("orders-detail", args=[other_order])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                reverse("orders-cancel", args=[other_order]), {}, format="json"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                reverse("orders-transition", args=[order_id]),
                {"target_status": "processing"},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                reverse("orders-collect-payment", args=[order_id]), {}, format="json"
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.client.credentials()
        self.authenticate()
        self.assertEqual(
            self.client.get(reverse("orders-detail", args=[order_id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.confirm_quote(quote_id).status_code, status.HTTP_404_NOT_FOUND
        )
        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)
        cancellation = self.client.post(
            reverse("orders-cancel", args=[order_id]), {}, format="json"
        )
        self.assertEqual(
            cancellation.status_code, status.HTTP_200_OK, cancellation.data
        )
        self.assertEqual(cancellation.data["data"]["status"], Order.Status.CANCELLED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 1)

    def test_guest_checkout_cannot_use_customer_quote_or_change_cart_after_quote(self):
        self.authenticate()
        self.add_item()
        customer_quote_id = self.create_quote().data["data"]["quote_id"]
        guest = self.start_guest_checkout()
        self.assertEqual(
            self.confirm_quote(customer_quote_id).status_code, status.HTTP_404_NOT_FOUND
        )
        guest_quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        self.add_item()
        self.assertEqual(
            self.confirm_quote(guest_quote_id).status_code, status.HTTP_409_CONFLICT
        )
        self.assertFalse(Order.objects.exists())

    def test_guest_order_survives_guest_cleanup_and_can_be_fulfilled_by_staff(self):
        guest = self.start_guest_checkout()
        quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id).data["data"]["id"]
        GuestUser.objects.filter(pk=guest.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.client.credentials()
        self.assertEqual(
            self.client.post(reverse("guest-users"), {}, format="json").status_code,
            status.HTTP_201_CREATED,
        )
        self.assertFalse(GuestUser.objects.filter(pk=guest.pk).exists())
        order = Order.objects.get(pk=order_id)
        self.assertIsNone(order.guest_id)
        self.assertIsNone(order.quote.guest_id)
        self.assertEqual(
            order.address_snapshot["address_line"], "Guest delivery street"
        )
        self.assertEqual(order.billing_address_snapshot, order.address_snapshot)
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        self.authenticate()
        self.assertEqual(
            self.client.get(reverse("orders-detail", args=[order_id])).status_code,
            status.HTTP_200_OK,
        )
        for target in (
            Order.Status.PROCESSING,
            Order.Status.PACKED,
            Order.Status.SHIPPED,
            Order.Status.DELIVERED,
        ):
            response = self.client.post(
                reverse("orders-transition", args=[order_id]),
                {"target_status": target},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        response = self.client.post(
            reverse("orders-collect-payment", args=[order_id]), {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 4)
        self.assertEqual(self.product.reserved_quantity, 0)

    def test_merging_guest_cart_invalidates_unconfirmed_guest_quote(self):
        guest = self.start_guest_checkout()
        quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        self.authenticate()
        self.assertEqual(
            self.client.post(reverse("cart-merge"), {}, format="json").status_code,
            status.HTTP_200_OK,
        )
        self.assertFalse(CheckoutQuote.objects.filter(pk=quote_id).exists())
        self.client.force_authenticate(user=None)
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)
        self.assertEqual(self.add_item().status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            self.confirm_quote(quote_id).status_code, status.HTTP_404_NOT_FOUND
        )

    def test_guest_quote_revalidates_price_delivery_area_and_promo(self):
        guest = self.start_guest_checkout()
        quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        self.product.default_price = Decimal("110")
        self.product.save(update_fields=["default_price"])
        self.assertEqual(
            self.confirm_quote(quote_id).status_code, status.HTTP_409_CONFLICT
        )
        promo = PromoCode.objects.create(code="GUEST", discount_percent=5)
        quote_id = self.create_guest_quote(guest, promo_code=promo.code).data["data"][
            "quote_id"
        ]
        promo.is_active = False
        promo.save(update_fields=["is_active"])
        self.assertEqual(
            self.confirm_quote(quote_id).status_code, status.HTTP_409_CONFLICT
        )
        quote_id = self.create_guest_quote(guest).data["data"]["quote_id"]
        self.area.is_active = False
        self.area.save(update_fields=["is_active"])
        self.assertEqual(
            self.confirm_quote(quote_id).status_code, status.HTTP_409_CONFLICT
        )
        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 0)
        self.assertEqual(Cart.objects.get(guest=guest).items.count(), 1)

    def test_cart_rejects_unavailable_quantity_without_changing_line(self):
        self.authenticate()
        self.add_item(2)

        response = self.add_item(4)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Cart.objects.get(user=self.user).items.get().quantity, 2)
        self.assertEqual(response.data["errors"]["available_quantity"], "5")

    def test_cart_rejects_product_hidden_by_its_catalog_parent(self):
        self.category.is_published = False
        self.category.save(update_fields=["is_published", "updated_at"])
        self.authenticate()

        response = self.add_item(1)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Cart.objects.get(user=self.user).items.exists())

    def test_cart_addition_is_idempotent_when_key_is_retried(self):
        self.authenticate()

        first = self.add_item(2, key="add-cleanser")
        second = self.add_item(2, key="add-cleanser")

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Cart.objects.get(user=self.user).items.get().quantity, 2)

    def test_cart_item_is_not_visible_to_another_owner(self):
        self.authenticate()
        item_id = self.add_item(1).data["data"]["items"][0]["id"]
        self.authenticate(self.other_user)

        response = self.client.patch(
            reverse("cart-item", args=[item_id]), {"quantity": 2}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_guest_cart_can_merge_into_customer_cart_once(self):
        guest = GuestUser.objects.create(session_key="guest-merge")
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)
        self.add_item(2)
        self.client.credentials()
        self.authenticate()
        self.add_item(1)
        self.client.credentials(HTTP_X_GUEST_TOKEN=guest.session_key)

        response = self.client.post(reverse("cart-merge"), {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(Cart.objects.get(user=self.user).items.get().quantity, 3)
        self.assertFalse(Cart.objects.filter(guest=guest).exists())

    def test_checkout_is_atomic_snapshot_and_idempotent(self):
        self.authenticate()
        self.add_item(2)
        quote_response = self.create_quote()
        quote_id = quote_response.data["data"]["quote_id"]

        first = self.confirm_quote(quote_id)
        second = self.confirm_quote(quote_id)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(first.data["data"]["id"], second.data["data"]["id"])
        self.assertEqual(Order.objects.count(), 1)
        order = Order.objects.get()
        self.assertEqual(order.total, Decimal("225.00"))
        self.assertEqual(order.items.get().title_snapshot, "Cleanser")
        self.assertEqual(order.address_snapshot["address_line"], "1 Main Street")
        self.assertFalse(Cart.objects.get(user=self.user).items.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 2)

    def test_checkout_uses_address_snapshot_from_quote_creation(self):
        self.authenticate()
        self.add_item(1)
        quote_id = self.create_quote().data["data"]["quote_id"]
        self.address.address_line = "Changed after quote"
        self.address.save(update_fields=["address_line", "updated_at"])

        response = self.confirm_quote(quote_id, key="address-snapshot")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            Order.objects.get().address_snapshot["address_line"], "1 Main Street"
        )

    def test_checkout_confirmation_is_independent_of_response_language(self):
        self.product.title_en = "Cleanser"
        self.product.title_ar = "غسول"
        self.product.save(update_fields=["title_en", "title_ar", "updated_at"])
        self.authenticate()
        self.add_item(1)
        with translation.override("en"):
            quote_id = self.create_quote().data["data"]["quote_id"]

        response = self.client.post(
            reverse("checkout-confirm"),
            {"quote_id": quote_id},
            format="json",
            HTTP_IDEMPOTENCY_KEY="language-independent",
            HTTP_ACCEPT_LANGUAGE="ar",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Order.objects.get().items.get().title_snapshot, "Cleanser")

    def test_checkout_rejects_changed_price_without_reserving_stock(self):
        self.authenticate()
        self.add_item(1)
        quote_id = self.create_quote().data["data"]["quote_id"]
        self.product.default_price = Decimal("120.00")
        self.product.save(update_fields=["default_price", "updated_at"])

        response = self.confirm_quote(quote_id)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 0)

    def test_customer_can_cancel_only_confirmed_order_and_release_stock(self):
        self.authenticate()
        self.add_item(2)
        quote_id = self.create_quote().data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id).data["data"]["id"]

        response = self.client.post(
            reverse("orders-cancel", args=[order_id]),
            {"reason": "Changed my mind"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        order = Order.objects.get(pk=order_id)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.CANCELLED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 0)

    def test_staff_transitions_order_in_sequence_and_deducts_on_shipping(self):
        self.authenticate()
        self.add_item(2)
        quote_id = self.create_quote().data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id).data["data"]["id"]
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.user.user_permissions.add(
            Permission.objects.get(codename="view_order"),
            Permission.objects.get(codename="change_order"),
        )

        for target in ["processing", "packed", "shipped", "delivered"]:
            response = self.client.post(
                reverse("orders-transition", args=[order_id]),
                {"target_status": target},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)
        self.assertEqual(self.product.reserved_quantity, 0)
        order = Order.objects.get(pk=order_id)
        self.assertEqual(order.status, Order.Status.DELIVERED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

    def test_cod_payment_collection_requires_shipped_order_and_is_idempotent(self):
        self.authenticate()
        self.add_item(1)
        quote_id = self.create_quote().data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id, key="collect-payment-order").data[
            "data"
        ]["id"]
        staff = User.objects.create_user(
            phone="01000000004",
            email="collector@example.com",
            full_name="Collector",
            password="pass12345",
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )
        self.authenticate(staff)

        early = self.client.post(
            reverse("orders-collect-payment", args=[order_id]), {}, format="json"
        )
        for target in ["processing", "packed", "shipped"]:
            self.client.post(
                reverse("orders-transition", args=[order_id]),
                {"target_status": target},
                format="json",
            )
        collected = self.client.post(
            reverse("orders-collect-payment", args=[order_id]), {}, format="json"
        )
        repeated = self.client.post(
            reverse("orders-collect-payment", args=[order_id]), {}, format="json"
        )

        self.assertEqual(early.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(collected.status_code, status.HTTP_200_OK)
        self.assertEqual(
            collected.data["data"]["payment_status"], Order.PaymentStatus.COLLECTED
        )
        self.assertEqual(repeated.status_code, status.HTTP_200_OK)
        self.assertEqual(
            Order.objects.get(pk=order_id).payment_status,
            Order.PaymentStatus.COLLECTED,
        )

    def test_checkout_rejects_deactivated_delivery_area_after_quote(self):
        self.authenticate()
        self.add_item(1)
        quote_id = self.create_quote().data["data"]["quote_id"]
        self.area.is_active = False
        self.area.save(update_fields=["is_active", "updated_at"])

        response = self.confirm_quote(quote_id, key="inactive-area")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 0)

    def test_cleanup_expired_quotes_deletes_only_unconverted_quotes(self):
        self.authenticate()
        self.add_item(1)
        first_quote_id = self.create_quote().data["data"]["quote_id"]
        self.confirm_quote(first_quote_id, key="kept-quote-order")
        self.add_item(1)
        expired_quote_id = self.create_quote().data["data"]["quote_id"]
        CheckoutQuote.objects.filter(pk=expired_quote_id).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        output = StringIO()
        call_command("cleanup_expired_quotes", stdout=output)

        self.assertTrue(CheckoutQuote.objects.filter(pk=first_quote_id).exists())
        self.assertFalse(CheckoutQuote.objects.filter(pk=expired_quote_id).exists())
        self.assertIn("Deleted 1 expired checkout quote(s).", output.getvalue())

    def test_checkout_requires_cod_and_an_idempotency_key(self):
        self.authenticate()
        self.add_item(1)
        cart = Cart.objects.get(user=self.user)
        card_response = self.client.post(
            reverse("checkout-quote"),
            {
                "address_id": self.address.pk,
                "payment_method": "card",
                "cart_version": cart.version,
            },
            format="json",
        )
        quote_id = self.create_quote().data["data"]["quote_id"]
        confirm_response = self.client.post(
            reverse("checkout-confirm"), {"quote_id": quote_id}, format="json"
        )

        self.assertEqual(card_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(confirm_response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_idempotency_keys_are_limited_to_database_field_length(self):
        self.authenticate()
        cart_response = self.add_item(1, key="x" * 256)

        self.assertEqual(cart_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Cart.objects.get(user=self.user).items.exists())

        self.add_item(1)
        quote_id = self.create_quote().data["data"]["quote_id"]
        confirm_response = self.confirm_quote(quote_id, key="x" * 256)
        self.assertEqual(confirm_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Order.objects.exists())

    def test_staff_order_access_requires_order_model_permissions(self):
        self.authenticate()
        self.add_item(1)
        order_id = self.confirm_quote(
            self.create_quote().data["data"]["quote_id"], key="permission-order"
        ).data["data"]["id"]
        staff = User.objects.create_user(
            phone="01000000003",
            email="staff@example.com",
            full_name="Limited Staff",
            password="pass12345",
            is_active=True,
            is_staff=True,
        )
        self.authenticate(staff)

        list_response = self.client.get(reverse("orders-list"))
        transition_response = self.client.post(
            reverse("orders-transition", args=[order_id]),
            {"target_status": Order.Status.PROCESSING},
            format="json",
        )

        self.assertEqual(list_response.data["pagination"]["count"], 0)
        self.assertEqual(transition_response.status_code, status.HTTP_404_NOT_FOUND)

        staff.user_permissions.add(
            Permission.objects.get(codename="view_order"),
            Permission.objects.get(codename="change_order"),
        )
        staff = User.objects.get(pk=staff.pk)
        self.authenticate(staff)
        allowed_list = self.client.get(reverse("orders-list"))
        allowed_transition = self.client.post(
            reverse("orders-transition", args=[order_id]),
            {"target_status": Order.Status.PROCESSING},
            format="json",
        )
        self.assertEqual(allowed_list.data["pagination"]["count"], 1)
        self.assertEqual(allowed_transition.status_code, status.HTTP_200_OK)

    def test_ordered_product_delete_returns_conflict(self):
        self.authenticate()
        self.add_item(1)
        self.confirm_quote(
            self.create_quote().data["data"]["quote_id"], key="protected-product"
        )
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])

        response = self.client.delete(
            reverse("products-detail", args=[self.product.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())

    def test_valid_promo_code_discounts_quote_and_is_snapshotted_on_order(self):
        PromoCode.objects.create(code="SAVE20", discount_percent=20)
        self.authenticate()
        self.add_item(2)

        quote_response = self.create_quote("save20")
        order_response = self.confirm_quote(
            quote_response.data["data"]["quote_id"], key="promo-checkout"
        )

        self.assertEqual(quote_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(quote_response.data["data"]["promo_code"], "SAVE20")
        self.assertEqual(quote_response.data["data"]["discount"], Decimal("40.00"))
        self.assertEqual(quote_response.data["data"]["total"], Decimal("185.00"))
        self.assertEqual(order_response.status_code, status.HTTP_201_CREATED)
        order = Order.objects.get(pk=order_response.data["data"]["id"])
        self.assertEqual(order.promo_code, "SAVE20")
        self.assertEqual(order.discount, Decimal("40.00"))
        self.assertEqual(order.total, Decimal("185.00"))

    def test_inactive_or_expired_promo_code_is_rejected(self):
        PromoCode.objects.create(code="INACTIVE", discount_percent=10, is_active=False)
        PromoCode.objects.create(
            code="EXPIRED",
            discount_percent=10,
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        self.authenticate()
        self.add_item(1)

        inactive_response = self.create_quote("inactive")
        expired_response = self.create_quote("expired")

        self.assertEqual(inactive_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("promo_code", inactive_response.data["errors"])
        self.assertEqual(expired_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("promo_code", expired_response.data["errors"])

    def test_promo_code_is_revalidated_when_quote_is_confirmed(self):
        promo = PromoCode.objects.create(code="FLASH", discount_percent=15)
        self.authenticate()
        self.add_item(1)
        quote_id = self.create_quote("FLASH").data["data"]["quote_id"]
        promo.is_active = False
        promo.save(update_fields=["is_active", "updated_at"])

        response = self.confirm_quote(quote_id, key="expired-promo")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Order.objects.exists())

    def test_quote_revalidates_original_area_after_address_edit(self):
        self.authenticate()
        self.add_item()
        quote_id = self.create_quote().data["data"]["quote_id"]
        replacement = DeliveryArea.objects.create(
            name="Giza", delivery_fee=Decimal("50")
        )
        self.address.area = replacement
        self.address.save(update_fields=["area"])
        self.area.is_active = False
        self.area.save(update_fields=["is_active"])

        response = self.confirm_quote(quote_id)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(Order.objects.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 0)

    def test_quote_rejects_amount_exceeding_database_precision(self):
        self.product.stock_quantity = 101
        self.product.default_price = Decimal("99999999.99")
        self.product.save(update_fields=["stock_quantity", "default_price"])
        self.authenticate()
        self.assertEqual(self.add_item(101).status_code, status.HTTP_201_CREATED)
        response = self.create_quote()
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(CheckoutQuote.objects.exists())

    def test_removed_cart_item_cannot_be_updated_from_stale_instance(self):
        from rest_framework.exceptions import NotFound

        from apps.orders.services import update_cart_item

        self.authenticate()
        self.add_item()
        item = Cart.objects.get(user=self.user).items.get()
        Cart.objects.get(user=self.user).items.all().delete()
        with self.assertRaises(NotFound):
            update_cart_item(item, 2)

    def test_order_admin_cannot_create_or_delete_orders(self):
        from django.contrib import admin
        from django.test import RequestFactory

        from apps.orders.admin import OrderAdmin, OrderEventInline, OrderItemInline

        staff = User.objects.create_superuser(
            phone="01000010004",
            email="staff@example.test",
            full_name="Staff",
            password="StrongPass!123",
        )
        request = RequestFactory().post("/admin/")
        request.user = staff
        order_admin = OrderAdmin(Order, admin.site)
        self.assertFalse(order_admin.has_add_permission(request))
        self.assertFalse(order_admin.has_delete_permission(request))
        self.assertFalse(OrderItemInline(Order, admin.site).has_add_permission(request))
        self.assertFalse(
            OrderEventInline(Order, admin.site).has_add_permission(request)
        )

    def test_inconsistent_reservation_cannot_be_released(self):
        self.authenticate()
        self.add_item(2)
        quote_id = self.create_quote().data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id).data["data"]["id"]
        self.product.reserved_quantity = 0
        self.product.save(update_fields=["reserved_quantity"])
        response = self.client.post(reverse("orders-cancel", args=[order_id]), {})
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Order.objects.get(pk=order_id).status, Order.Status.CONFIRMED)

    def test_admin_cancellation_releases_stock_and_rejects_ineligible_batch(self):
        self.authenticate()
        orders = []
        for key in ("cancel-admin-first", "cancel-admin-second"):
            self.add_item()
            quote_id = self.create_quote().data["data"]["quote_id"]
            orders.append(self.confirm_quote(quote_id, key=key).data["data"]["id"])
        first_id, second_id = orders
        staff = User.objects.create_user(
            phone="01000010008",
            full_name="Orders Staff",
            password="StrongPass!123",
            is_staff=True,
            is_active=True,
        )
        staff.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="orders", codename="change_order"
            )
        )
        self.client.force_authenticate(None)
        self.client.force_login(staff)
        url = reverse("admin:orders_order_changelist")
        self.client.post(
            url, {"action": "start_processing", "_selected_action": [second_id]}
        )
        response = self.client.post(
            url, {"action": "cancel_confirmed", "_selected_action": orders}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Order.objects.get(pk=first_id).status, Order.Status.CONFIRMED)
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 2)

        response = self.client.post(
            url, {"action": "cancel_confirmed", "_selected_action": [first_id]}
        )
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get(pk=first_id)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.payment_status, Order.PaymentStatus.CANCELLED)
        self.assertTrue(order.stock_released)
        self.assertEqual(order.events.last().actor_id, staff.pk)
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 1)
        self.assertEqual(self.product.stock_quantity, 5)

    def test_quote_currency_cannot_change_before_confirmation(self):
        self.authenticate()
        self.add_item()
        with override_settings(DEFAULT_CURRENCY="EGP"):
            quoted = self.create_quote()
        quote_id = quoted.data["data"]["quote_id"]
        self.assertEqual(quoted.data["data"]["currency"], "EGP")
        self.assertEqual(CheckoutQuote.objects.get(pk=quote_id).currency, "EGP")
        with override_settings(DEFAULT_CURRENCY="SAR"):
            response = self.confirm_quote(quote_id)
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertFalse(Order.objects.exists())
            self.assertTrue(Cart.objects.get(user=self.user).items.exists())
            self.product.refresh_from_db()
            self.assertEqual(self.product.reserved_quantity, 0)

            new_quote = self.create_quote()
            self.assertEqual(new_quote.data["data"]["currency"], "SAR")
            confirmed = self.confirm_quote(new_quote.data["data"]["quote_id"])
            self.assertEqual(confirmed.status_code, status.HTTP_201_CREATED)
            self.assertEqual(confirmed.data["data"]["currency"], "SAR")

        # Retries return the original order and its actual currency.
        replay = self.confirm_quote(new_quote.data["data"]["quote_id"])
        self.assertEqual(replay.status_code, status.HTTP_200_OK)
        self.assertEqual(replay.data["data"]["currency"], "SAR")

    def test_admin_order_action_can_be_selected_and_run(self):
        self.authenticate()
        self.add_item()
        quote_id = self.create_quote().data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id).data["data"]["id"]
        staff = User.objects.create_superuser(
            phone="01000010006",
            email="orders@example.test",
            full_name="Orders Staff",
            password="StrongPass!123",
        )
        self.client.force_authenticate(None)
        self.client.force_login(staff)
        url = reverse("admin:orders_order_changelist")

        with translation.override("en"):
            response = self.client.get(url)
            self.assertContains(response, "admin/css/wasla-admin-actions.css")
            self.assertContains(response, "admin/js/wasla-order-actions.js")
            self.assertContains(response, 'x-model="action"')
            self.assertContains(response, 'x-show="action"')
            self.assertContains(response, 'value="start_processing"')
            self.assertContains(
                response, 'data-order-actions="cancel_confirmed start_processing"'
            )

        def run_action(action):
            response = self.client.post(
                url, {"action": action, "_selected_action": [order_id], "index": 0}
            )
            self.assertEqual(response.status_code, 302)
            return Order.objects.get(pk=order_id)

        for action in (
            "mark_packed",
            "mark_shipped",
            "mark_delivered",
            "mark_payment_collected",
        ):
            order = run_action(action)
            self.assertEqual(order.status, Order.Status.CONFIRMED)
            self.assertEqual(order.payment_status, Order.PaymentStatus.PENDING)

        for action, expected_status, available in (
            ("start_processing", Order.Status.PROCESSING, "mark_packed"),
            ("mark_packed", Order.Status.PACKED, "mark_shipped"),
            (
                "mark_shipped",
                Order.Status.SHIPPED,
                "mark_delivered mark_payment_collected",
            ),
        ):
            self.assertEqual(run_action(action).status, expected_status)
            self.assertContains(
                self.client.get(url), f'data-order-actions="{available}"'
            )

        self.assertEqual(
            run_action("mark_payment_collected").payment_status,
            Order.PaymentStatus.COLLECTED,
        )
        self.assertContains(self.client.get(url), 'data-order-actions="mark_delivered"')
        self.assertEqual(run_action("mark_delivered").status, Order.Status.DELIVERED)
        self.assertContains(self.client.get(url), 'data-order-actions=""')

    def test_admin_mixed_order_selection_is_rejected_without_partial_updates(self):
        from django.contrib import admin

        self.authenticate()
        order_ids = []
        for key in ("first-admin-order", "second-admin-order"):
            self.add_item()
            quote_id = self.create_quote().data["data"]["quote_id"]
            order_ids.append(self.confirm_quote(quote_id, key=key).data["data"]["id"])
        first_id, second_id = order_ids
        self.client.force_authenticate(None)
        staff = User.objects.create_superuser(
            phone="01000010007", email="bulk@example.test", password="StrongPass!123"
        )
        self.client.force_login(staff)
        url = reverse("admin:orders_order_changelist")
        with patch.object(admin.site._registry[Order], "list_per_page", 1):
            self.assertContains(
                self.client.get(url),
                'data-all-actions="cancel_confirmed start_processing"',
            )
            self.client.post(
                url, {"action": "start_processing", "_selected_action": [first_id]}
            )
            self.assertContains(self.client.get(url), 'data-all-actions=""')
            for select_across in ("0", "1"):
                response = self.client.post(
                    url,
                    {
                        "action": "mark_packed",
                        "_selected_action": order_ids,
                        "select_across": select_across,
                        "index": 0,
                    },
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(
                    Order.objects.get(pk=first_id).status, Order.Status.PROCESSING
                )
                self.assertEqual(
                    Order.objects.get(pk=second_id).status, Order.Status.CONFIRMED
                )
                self.assertFalse(
                    Order.objects.get(pk=first_id)
                    .events.filter(to_status=Order.Status.PACKED)
                    .exists()
                )

    def test_admin_shipping_preserves_saved_tracking_information(self):
        from apps.orders.services import transition_order

        self.authenticate()
        self.add_item()
        quote_id = self.create_quote().data["data"]["quote_id"]
        order_id = self.confirm_quote(quote_id).data["data"]["id"]
        order = Order.objects.get(pk=order_id)
        staff = User.objects.create_superuser(
            phone="01000010005",
            email="shipping@example.test",
            full_name="Shipping",
            password="StrongPass!123",
        )
        transition_order(order, staff, Order.Status.PROCESSING)
        order = transition_order(order, staff, Order.Status.PACKED)
        order.shipping_company = "Carrier"
        order.tracking_number = "TRACK-1"
        order.save(update_fields=["shipping_company", "tracking_number"])
        self.client.force_authenticate(None)
        self.client.force_login(staff)
        response = self.client.post(
            reverse("admin:orders_order_changelist"),
            {"action": "mark_shipped", "_selected_action": [order.pk]},
        )
        self.assertEqual(response.status_code, 302)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.SHIPPED)
        self.assertEqual(order.shipping_company, "Carrier")
        self.assertEqual(order.tracking_number, "TRACK-1")


class OrderAlignmentApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.brand = Brand.objects.create(title="Wasla", is_published=True)
        self.store = Store.objects.create(title="Main", is_published=True)
        self.category = Category.objects.create(title="Skin", is_published=True)
        self.product = Product.objects.create(
            store=self.store,
            category=self.category,
            brand=self.brand,
            title="Cleanser",
            description="Gentle cleanser",
            sku="CLN-2",
            default_price=Decimal("100.00"),
            stock_quantity=10,
            variant_label="50ml",
            image="products/cleanser.jpg",
            is_published=True,
        )
        self.user = User.objects.create_user(
            phone="01000000011",
            email="order-user@example.com",
            full_name="Order User",
            password="pass12345",
            is_active=True,
        )
        self.area = DeliveryArea.objects.create(
            name="Cairo", delivery_fee=Decimal("25.00")
        )
        self.address = Address.objects.create(
            user=self.user,
            recipient_name="Customer",
            phone=self.user.phone,
            area=self.area,
            address_line="1 Main Street",
            is_default=True,
        )
        self.billing_address = Address.objects.create(
            user=self.user,
            recipient_name="Billing",
            phone=self.user.phone,
            area=self.area,
            address_line="Billing Street",
        )

    def authenticate(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def add_item(self, quantity=1):
        return self.client.post(
            reverse("cart-items"),
            {"product_id": self.product.pk, "quantity": quantity},
            format="json",
        )

    def quote_payload(self):
        cart = Cart.objects.get(user=self.user)
        return {
            "address_id": self.address.pk,
            "payment_method": "cod",
            "cart_version": cart.version,
        }

    def test_cart_promo_preview_returns_discount_and_validates_code(self):
        PromoCode.objects.create(code="SAVE10", discount_percent=10)
        self.authenticate()

        empty_response = self.client.post(
            reverse("cart-promo"), {"code": "SAVE10"}, format="json"
        )
        self.add_item(2)
        invalid_response = self.client.post(
            reverse("cart-promo"), {"code": "MISSING"}, format="json"
        )
        valid_response = self.client.post(
            reverse("cart-promo"), {"code": "save10"}, format="json"
        )

        self.assertEqual(empty_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cart", empty_response.data["errors"])
        self.assertEqual(invalid_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("promo_code", invalid_response.data["errors"])
        self.assertEqual(valid_response.status_code, status.HTTP_200_OK)
        self.assertEqual(valid_response.data["data"]["promo_code"], "SAVE10")
        self.assertEqual(valid_response.data["data"]["subtotal"], Decimal("200.00"))
        self.assertEqual(valid_response.data["data"]["discount"], Decimal("20.00"))
        self.assertEqual(valid_response.data["data"]["total"], Decimal("180.00"))
        self.assertEqual(valid_response.data["data"]["currency"], "EGP")

    def test_quote_and_order_apply_free_shipping_threshold(self):
        self.product.default_price = Decimal("4500.00")
        self.product.save(update_fields=["default_price", "updated_at"])
        self.authenticate()
        self.add_item(1)

        quote = self.client.post(
            reverse("checkout-quote"), self.quote_payload(), format="json"
        )
        order = self.client.post(
            reverse("checkout-confirm"),
            {"quote_id": quote.data["data"]["quote_id"]},
            format="json",
            HTTP_IDEMPOTENCY_KEY="free-shipping",
        )

        self.assertEqual(quote.status_code, status.HTTP_201_CREATED)
        self.assertEqual(quote.data["data"]["delivery_fee"], Decimal("0.00"))
        self.assertEqual(quote.data["data"]["total"], Decimal("4500.00"))
        self.assertNotIn("free_shipping_threshold", quote.data["data"])
        self.assertEqual(order.status_code, status.HTTP_201_CREATED)
        self.assertEqual(order.data["data"]["delivery_fee"], Decimal("0.00"))
        self.assertEqual(order.data["data"]["total"], Decimal("4500.00"))

    def test_quote_and_order_snapshot_billing_eta_items_and_marketing(self):
        self.area.min_delivery_days = 2
        self.area.max_delivery_days = 4
        self.area.save(
            update_fields=["min_delivery_days", "max_delivery_days", "updated_at"]
        )
        self.authenticate()
        self.add_item(1)
        payload = self.quote_payload()
        payload.update(
            {
                "billing_address_id": self.billing_address.pk,
                "marketing_email": True,
                "marketing_whatsapp": True,
            }
        )

        quote = self.client.post(reverse("checkout-quote"), payload, format="json")
        quote_data = quote.data["data"]
        confirm = self.client.post(
            reverse("checkout-confirm"),
            {"quote_id": quote_data["quote_id"]},
            format="json",
            HTTP_IDEMPOTENCY_KEY="alignment-order",
        )
        order_data = confirm.data["data"]

        self.assertEqual(quote.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            quote_data["billing_address_snapshot"]["address_line"],
            "Billing Street",
        )
        self.assertEqual(quote_data["address_snapshot"]["min_delivery_days"], 2)
        self.assertEqual(quote_data["address_snapshot"]["max_delivery_days"], 4)
        self.assertEqual(quote_data["items"][0]["variant_label"], "50ml")
        self.assertTrue(
            quote_data["items"][0]["image"].endswith("/media/products/cleanser.jpg")
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.marketing_email)
        self.assertTrue(self.user.marketing_whatsapp)

        self.assertEqual(confirm.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("order_number", order_data)
        self.assertEqual(
            order_data["billing_address_snapshot"]["address_line"],
            "Billing Street",
        )
        self.assertEqual(order_data["address_snapshot"]["min_delivery_days"], 2)
        self.assertEqual(order_data["items"][0]["variant_label"], "50ml")
        self.assertTrue(
            order_data["items"][0]["image"].endswith("/media/products/cleanser.jpg")
        )

    def test_shipping_transition_stores_company_and_tracking_number(self):
        self.authenticate()
        self.add_item(1)
        quote_id = self.client.post(
            reverse("checkout-quote"), self.quote_payload(), format="json"
        ).data["data"]["quote_id"]
        order_id = self.client.post(
            reverse("checkout-confirm"),
            {"quote_id": quote_id},
            format="json",
            HTTP_IDEMPOTENCY_KEY="shipping-order",
        ).data["data"]["id"]
        staff = User.objects.create_user(
            phone="01000000012",
            email="order-staff@example.com",
            full_name="Staff",
            password="pass12345",
            is_active=True,
            is_staff=True,
            is_superuser=True,
        )
        self.authenticate(staff)
        for target in (Order.Status.PROCESSING, Order.Status.PACKED):
            self.client.post(
                reverse("orders-transition", args=[order_id]),
                {"target_status": target},
                format="json",
            )

        shipped = self.client.post(
            reverse("orders-transition", args=[order_id]),
            {
                "target_status": Order.Status.SHIPPED,
                "shipping_company": " Aramex ",
                "tracking_number": "TRK-123",
            },
            format="json",
        )

        self.assertEqual(shipped.status_code, status.HTTP_200_OK)
        self.assertEqual(shipped.data["data"]["shipping_company"], "Aramex")
        self.assertEqual(shipped.data["data"]["tracking_number"], "TRK-123")
        order = Order.objects.get(pk=order_id)
        self.assertEqual(order.shipping_company, "Aramex")
        self.assertEqual(order.tracking_number, "TRK-123")

    def test_delivery_area_exposes_and_validates_eta_window(self):
        self.area.min_delivery_days = 2
        self.area.max_delivery_days = 4
        self.area.save(
            update_fields=["min_delivery_days", "max_delivery_days", "updated_at"]
        )

        response = self.client.get(reverse("delivery-areas-list"))
        invalid = DeliveryAreaSerializer(
            data={
                "name": "Alexandria",
                "delivery_fee": "30.00",
                "min_delivery_days": 5,
                "max_delivery_days": 2,
            }
        )

        self.assertEqual(response.data["data"][0]["min_delivery_days"], 2)
        self.assertEqual(response.data["data"][0]["max_delivery_days"], 4)
        self.assertFalse(invalid.is_valid())
        self.assertIn("max_delivery_days", invalid.errors)

    def test_cart_item_response_references_product_by_id(self):
        self.authenticate()

        response = self.add_item(1)

        item = response.data["data"]["items"][0]
        self.assertEqual(item["product_id"], self.product.pk)
        self.assertNotIn("product", item)

    @patch.object(CartRateThrottle, "THROTTLE_RATES", {"cart": "2/minute"})
    def test_cart_endpoints_are_throttled_per_owner(self):
        self.authenticate()

        first = self.add_item(1)
        second = self.add_item(1)
        third = self.add_item(1)

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(third.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @patch.object(CheckoutRateThrottle, "THROTTLE_RATES", {"checkout": "1/minute"})
    def test_checkout_quote_is_throttled(self):
        self.authenticate()
        self.add_item(1)

        first = self.client.post(
            reverse("checkout-quote"), self.quote_payload(), format="json"
        )
        second = self.client.post(
            reverse("checkout-quote"), self.quote_payload(), format="json"
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
