from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from django.db import close_old_connections, connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from apps.accounts.models import Address, GuestUser, User
from apps.catalog.models import Brand, Category, Product, Store
from apps.core.exceptions import Conflict
from apps.orders.models import Cart, CartItem, DeliveryArea, Order
from apps.orders.services import confirm_checkout, create_checkout_quote


class CheckoutConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_two_customers_cannot_reserve_the_last_unit(self):
        self.assert_last_unit_conflict(mixed_owners=False)

    @skipUnlessDBFeature("has_select_for_update")
    def test_guest_and_customer_cannot_reserve_the_last_unit(self):
        self.assert_last_unit_conflict(mixed_owners=True)

    def make_product(self):
        return Product.objects.create(
            title="Last item",
            store=Store.objects.create(title="Store", is_published=True),
            category=Category.objects.create(title="Category", is_published=True),
            brand=Brand.objects.create(title="Brand", is_published=True),
            default_price=Decimal("100.00"),
            stock_quantity=1,
            sku="LAST",
            is_published=True,
        )

    def assert_last_unit_conflict(self, mixed_owners):
        product = self.make_product()
        customers = []
        for number in (1, 2):
            address = Address(
                recipient_name=f"Customer {number}",
                phone=f"0100002000{number}",
                area=DeliveryArea.objects.create(name=f"Area {number}", delivery_fee=0),
                address_line="Delivery address",
            )
            if mixed_owners and number == 2:
                user = GuestUser.objects.create(session_key="concurrent-guest")
                cart = Cart.objects.create(guest=user)
            else:
                user = User.objects.create_user(
                    phone=address.phone,
                    full_name=address.recipient_name,
                    is_active=True,
                )
                address.user = user
                address.is_default = True
                address.save()
                cart = Cart.objects.create(user=user)
            CartItem.objects.create(cart=cart, product=product, quantity=1)
            quote = create_checkout_quote(user, address, cart.version)
            customers.append((type(user), user.pk, quote.pk))

        outcomes = self.concurrent_checkout(customers)
        self.assertCountEqual(outcomes, ["created", "conflict"])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(CartItem.objects.count(), 1)
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 1)
        self.assertEqual(product.reserved_quantity, 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_guest_retries_create_only_one_order(self):
        product = self.make_product()
        guest = GuestUser.objects.create(session_key="concurrent-retry")
        address = Address(
            recipient_name="Guest",
            phone="01000020003",
            area=DeliveryArea.objects.create(name="Area", delivery_fee=0),
            address_line="Delivery address",
        )
        cart = Cart.objects.create(guest=guest)
        CartItem.objects.create(cart=cart, product=product, quantity=1)
        quote = create_checkout_quote(guest, address, cart.version)
        request = (GuestUser, guest.pk, quote.pk)

        outcomes = self.concurrent_checkout([request, request])
        self.assertCountEqual(outcomes, ["created", "replayed"])
        self.assertEqual(Order.objects.count(), 1)
        self.assertFalse(CartItem.objects.exists())
        product.refresh_from_db()
        self.assertEqual(product.reserved_quantity, 1)

    def concurrent_checkout(self, customers):
        barrier = Barrier(2)

        def checkout(customer):
            close_old_connections()
            owner_model, owner_id, quote_id = customer
            try:
                user = owner_model.objects.get(pk=owner_id)
                barrier.wait(timeout=10)
                _, created = confirm_checkout(user, quote_id, "", "same-key")
                return "created" if created else "replayed"
            except Conflict:
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            return list(executor.map(checkout, customers))
