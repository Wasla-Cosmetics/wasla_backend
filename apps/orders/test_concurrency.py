from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from django.db import close_old_connections, connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from apps.accounts.models import Address, User
from apps.catalog.models import Brand, Category, Product, Store
from apps.core.exceptions import Conflict
from apps.orders.models import Cart, CartItem, DeliveryArea, Order
from apps.orders.services import confirm_checkout, create_checkout_quote


class CheckoutConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_two_customers_cannot_reserve_the_last_unit(self):
        product = Product.objects.create(
            title="Last item",
            store=Store.objects.create(title="Store", is_published=True),
            category=Category.objects.create(title="Category", is_published=True),
            brand=Brand.objects.create(title="Brand", is_published=True),
            default_price=Decimal("100.00"),
            stock_quantity=1,
            sku="LAST",
            is_published=True,
        )
        customers = []
        for number in (1, 2):
            user = User.objects.create_user(
                phone=f"0100002000{number}",
                full_name=f"Customer {number}",
                is_active=True,
            )
            address = Address.objects.create(
                user=user,
                recipient_name=user.full_name,
                phone=user.phone,
                area=DeliveryArea.objects.create(name=f"Area {number}", delivery_fee=0),
                address_line="Delivery address",
                is_default=True,
            )
            cart = Cart.objects.create(user=user)
            CartItem.objects.create(cart=cart, product=product, quantity=1)
            quote = create_checkout_quote(user, address, cart.version)
            customers.append((user.pk, quote.pk))

        barrier = Barrier(2)

        def checkout(customer):
            close_old_connections()
            user_id, quote_id = customer
            try:
                user = User.objects.get(pk=user_id)
                barrier.wait(timeout=10)
                _, created = confirm_checkout(user, quote_id, "", "same-key")
                return "created" if created else "replayed"
            except Conflict:
                return "conflict"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(checkout, customers))

        self.assertCountEqual(outcomes, ["created", "conflict"])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(CartItem.objects.count(), 1)
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 1)
        self.assertEqual(product.reserved_quantity, 1)
