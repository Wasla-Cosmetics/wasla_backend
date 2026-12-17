from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.authentication.models import GuestUser
from apps.order.models import Address, Cart, DeliveryArea, Order, PromoCode
from apps.store.models import Branch, Brand, Category, Product

User = get_user_model()


class OrderFeatureTests(APITestCase):
    def setUp(self):
        self.brand = Brand.objects.create(title="Wasla", is_published=True)
        self.branch = Branch.objects.create(
            brand=self.brand, title="Main", is_published=True
        )
        self.category = Category.objects.create(
            branch=self.branch, title="Skin", is_published=True
        )
        self.product = Product.objects.create(
            category=self.category,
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

    def test_cart_rejects_unavailable_quantity_without_changing_line(self):
        self.authenticate()
        self.add_item(2)

        response = self.add_item(4)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(Cart.objects.get(user=self.user).items.get().quantity, 2)
        self.assertEqual(response.data["errors"]["available_quantity"], "5")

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

    def test_addresses_are_owner_scoped_and_keep_one_default(self):
        self.authenticate()
        response = self.client.post(
            reverse("addresses-list"),
            {
                "recipient_name": "Second",
                "phone": "01000000003",
                "area_id": self.area.pk,
                "address_line": "2 Main Street",
                "is_default": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.address.refresh_from_db()
        self.assertFalse(self.address.is_default)
        self.authenticate(self.other_user)
        detail = self.client.get(reverse("addresses-detail", args=[self.address.pk]))
        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)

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
        self.assertEqual(Order.objects.get(pk=order_id).status, Order.Status.DELIVERED)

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
