import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import (
    NotAuthenticated,
    NotFound,
    ValidationError,
)
from rest_framework.request import Request

from apps.accounts.models import Address, GuestUser, User
from apps.catalog.models import Product
from apps.core.exceptions import Conflict

from .models import (
    Cart,
    CartItem,
    CartOperation,
    CheckoutQuote,
    DeliveryArea,
    Order,
    OrderEvent,
    OrderItem,
    PromoCode,
)

MAX_MONEY = Decimal("9999999999.99")
MAX_QUANTITY = 2_147_483_647
ORDER_STATUS_TRANSITIONS: dict[str, str] = {
    Order.Status.CONFIRMED: Order.Status.PROCESSING,
    Order.Status.PROCESSING: Order.Status.PACKED,
    Order.Status.PACKED: Order.Status.SHIPPED,
    Order.Status.SHIPPED: Order.Status.DELIVERED,
}
PAYMENT_COLLECTION_STATUSES = (Order.Status.SHIPPED, Order.Status.DELIVERED)


def validate_totals(*values: Decimal) -> None:
    if any(value > MAX_MONEY for value in values):
        raise Conflict({"cart": _("Cart total exceeds the supported amount.")})


def cart_queryset() -> Any:
    return Cart.objects.prefetch_related(
        "items__product__store",
        "items__product__category",
        "items__product__brand",
        "items__product__images",
    )


def owner_filter(user: Any) -> dict[str, Any]:
    if isinstance(user, User) and user.is_authenticated:
        return {"user": user}
    if isinstance(user, GuestUser):
        if user.expires_at <= timezone.now():
            raise NotAuthenticated(_("Guest session has expired."))
        return {"guest": user}
    raise NotAuthenticated(_("Authentication or a guest token is required."))


def lock_checkout_owner(user: User | GuestUser) -> User | GuestUser:
    owner_filter(user)
    if isinstance(user, GuestUser):
        guest = GuestUser.objects.select_for_update().filter(pk=user.pk).first()
        if guest is None or guest.expires_at <= timezone.now():
            raise NotAuthenticated(_("Guest session has expired."))
        return guest
    return User.objects.select_for_update().get(pk=user.pk)


def get_cart(request: Request, *, create: bool = True) -> Cart:
    owner = owner_filter(request.user)
    if create:
        cart = Cart.objects.get_or_create(**owner)[0]
        return cart_queryset().get(pk=cart.pk)
    try:
        return cart_queryset().get(**owner)
    except Cart.DoesNotExist as exc:
        raise NotFound(_("Cart does not exist.")) from exc


def lock_cart(cart_id: int) -> Cart:
    try:
        return Cart.objects.select_for_update().get(pk=cart_id)
    except Cart.DoesNotExist as exc:
        raise NotFound(_("Cart does not exist.")) from exc


def lock_product(product_id: int) -> Product:
    try:
        return (
            Product.objects.select_for_update(of=("self",))
            .select_related("store", "category", "brand")
            .get(pk=product_id)
        )
    except Product.DoesNotExist as exc:
        raise Conflict({"product_id": _("This product is not available.")}) from exc


def bump_cart_version(cart: Cart) -> None:
    current = lock_cart(cart.pk)
    current.version += 1
    current.save(update_fields=["version", "updated_at"])
    cart.version = current.version
    cart.updated_at = current.updated_at


@transaction.atomic
def add_cart_item(
    cart: Cart,
    product: Product,
    quantity: int,
    idempotency_key: str = "",
) -> Cart:
    cart = lock_cart(cart.pk)
    request_hash = hashlib.sha256(f"{product.pk}:{quantity}".encode()).hexdigest()
    if idempotency_key:
        operation = CartOperation.objects.filter(cart=cart, key=idempotency_key).first()
        if operation:
            if operation.request_hash != request_hash:
                raise Conflict(
                    {"idempotency_key": _("This key was used for another request.")}
                )
            return cart_queryset().get(pk=cart.pk)

    product = lock_product(product.pk)
    if not product.is_available_for_sale():
        raise Conflict({"product_id": _("This product is not available.")})

    item = (
        CartItem.objects.select_for_update().filter(cart=cart, product=product).first()
    )
    new_quantity = quantity + (item.quantity if item else 0)
    if new_quantity > product.available_quantity:
        raise Conflict(
            {
                "quantity": _("Requested quantity is unavailable."),
                "available_quantity": str(product.available_quantity),
            }
        )
    if item:
        item.quantity = new_quantity
        item.save(update_fields=["quantity", "updated_at"])
    else:
        CartItem.objects.create(cart=cart, product=product, quantity=quantity)
    if idempotency_key:
        CartOperation.objects.create(
            cart=cart, key=idempotency_key, request_hash=request_hash
        )
    bump_cart_version(cart)
    return cart_queryset().get(pk=cart.pk)


@transaction.atomic
def update_cart_item(item: CartItem, quantity: int) -> Cart:
    cart = lock_cart(item.cart_id)
    current = CartItem.objects.filter(pk=item.pk, cart=cart).first()
    if current is None:
        raise NotFound(_("Cart item does not exist."))
    item = current
    product = lock_product(item.product_id)
    if not product.is_available_for_sale():
        raise Conflict({"product_id": _("This product is not available.")})
    if quantity > product.available_quantity:
        raise Conflict(
            {
                "quantity": _("Requested quantity is unavailable."),
                "available_quantity": str(product.available_quantity),
            }
        )
    item.quantity = quantity
    item.save(update_fields=["quantity", "updated_at"])
    bump_cart_version(cart)
    return cart_queryset().get(pk=cart.pk)


@transaction.atomic
def remove_cart_item(item: CartItem) -> Cart:
    cart = lock_cart(item.cart_id)
    deleted, _details = CartItem.objects.filter(pk=item.pk, cart=cart).delete()
    if not deleted:
        raise NotFound(_("Cart item does not exist."))
    bump_cart_version(cart)
    return cart_queryset().get(pk=cart.pk)


@transaction.atomic
def clear_cart(cart: Cart) -> Cart:
    cart = lock_cart(cart.pk)
    cart.items.all().delete()
    bump_cart_version(cart)
    return cart_queryset().get(pk=cart.pk)


@transaction.atomic
def merge_guest_cart(user: User, guest: GuestUser) -> Cart:
    lock_checkout_owner(user)
    lock_checkout_owner(guest)
    user_cart, _created = Cart.objects.select_for_update().get_or_create(user=user)
    guest_cart = Cart.objects.select_for_update().filter(guest=guest).first()
    if not guest_cart:
        return cart_queryset().get(pk=user_cart.pk)

    for guest_item in guest_cart.items.select_related("product").all():
        item, created = CartItem.objects.get_or_create(
            cart=user_cart,
            product=guest_item.product,
            defaults={"quantity": guest_item.quantity},
        )
        if not created:
            item.quantity += guest_item.quantity
            if item.quantity > MAX_QUANTITY:
                raise Conflict({"quantity": _("Requested quantity is unavailable.")})
            item.save(update_fields=["quantity", "updated_at"])

    # The old guest quote must never be reusable against a newly created cart.
    CheckoutQuote.objects.filter(guest=guest, order__isnull=True).delete()
    guest_cart.delete()
    bump_cart_version(user_cart)
    return cart_queryset().get(pk=user_cart.pk)


@transaction.atomic
def create_checkout_quote(
    user: User | GuestUser,
    address: Address,
    cart_version: int,
    promo_code_value: str = "",
    billing_address: Address | None = None,
    marketing_email: bool | None = None,
    marketing_whatsapp: bool | None = None,
    guest_email: str = "",
) -> CheckoutQuote:
    # Serialize checkout, cart merging and address changes for the owner.
    user = lock_checkout_owner(user)
    owner = owner_filter(user)
    if isinstance(user, User):
        selected_address = (
            Address.objects.select_related("area")
            .filter(pk=address.pk, user=user, area__is_active=True)
            .first()
        )
        if selected_address is None:
            raise NotFound(_("Address does not exist."))
        address = selected_address
        if billing_address is not None:
            billing_address = (
                Address.objects.select_related("area")
                .filter(pk=billing_address.pk, user=user)
                .first()
            )
            if billing_address is None:
                raise NotFound(_("Billing address does not exist."))
    else:
        if marketing_email and not guest_email:
            raise ValidationError(
                {"guest_email": _("Email is required for email marketing consent.")}
            )
        # Guest addresses are validated, transient Address instances, never
        # records in a registered customer's address book.
        for field, inline_address in (
            ("shipping_address", address),
            ("billing_address", billing_address),
        ):
            if inline_address is None:
                continue
            if inline_address.pk is not None:
                raise ValidationError(
                    {field: _("Use an inline address for guest checkout.")}
                )
            area = DeliveryArea.objects.filter(
                pk=inline_address.area_id, is_active=True
            ).first()
            if area is None:
                raise ValidationError(
                    {field: _("Delivery area is no longer available.")}
                )
            inline_address.area = area
    try:
        cart = Cart.objects.select_for_update().get(**owner)
    except Cart.DoesNotExist as exc:
        raise Conflict({"cart": _("Cart is empty.")}) from exc
    if cart.version != cart_version:
        raise Conflict({"cart_version": _("Cart changed. Review it and try again.")})

    items = list(
        cart.items.select_related(
            "product__store", "product__category", "product__brand"
        ).order_by("product_id")
    )
    if not items:
        raise Conflict({"cart": _("Cart is empty.")})

    snapshot = []
    subtotal = Decimal("0")
    for item in items:
        product = item.product
        if not product.is_available_for_sale():
            raise Conflict({"cart": _("A product is no longer available.")})
        if item.quantity > product.available_quantity:
            raise Conflict(
                {
                    "cart": _("A product has insufficient stock."),
                    "product_id": str(product.pk),
                    "available_quantity": str(product.available_quantity),
                }
            )
        line_total = product.default_price * item.quantity
        subtotal += line_total
        snapshot.append(
            {
                "product_id": product.pk,
                "sku": product.sku or "",
                "title": product_snapshot_title(product),
                "variant_label": product.variant_label,
                "image": product.image.name or "",
                "unit_price": str(product.default_price),
                "quantity": item.quantity,
                "line_total": str(line_total),
            }
        )

    promo_code = None
    discount = Decimal("0")
    if promo_code_value:
        promo_code = (
            PromoCode.objects.select_for_update()
            .filter(code__iexact=promo_code_value.strip())
            .first()
        )
        if promo_code is None or not promo_code.is_valid_at():
            raise ValidationError(
                {"promo_code": _("Promo code is invalid or expired.")}
            )
        discount = (subtotal * promo_code.discount_percent / Decimal("100")).quantize(
            Decimal("0.01")
        )

    free_shipping_threshold = Decimal(getattr(settings, "FREE_SHIPPING_THRESHOLD", "0"))
    if free_shipping_threshold > 0 and subtotal >= free_shipping_threshold:
        delivery_fee = Decimal("0")
    else:
        delivery_fee = address.area.delivery_fee
    tax = Decimal("0")
    total = subtotal - discount + delivery_fee + tax
    validate_totals(subtotal, discount, delivery_fee, total)

    if isinstance(user, User):
        marketing_updates: list[str] = []
        if marketing_email is not None and user.marketing_email != marketing_email:
            user.marketing_email = marketing_email
            marketing_updates.append("marketing_email")
        if (
            marketing_whatsapp is not None
            and user.marketing_whatsapp != marketing_whatsapp
        ):
            user.marketing_whatsapp = marketing_whatsapp
            marketing_updates.append("marketing_whatsapp")
        if marketing_updates:
            user.save(update_fields=[*marketing_updates, "updated_at"])

    return CheckoutQuote.objects.create(
        **owner,
        address=address if isinstance(user, User) else None,
        promo_code=promo_code,
        promo_code_snapshot=promo_code.code if promo_code else "",
        cart_version=cart.version,
        currency=settings.DEFAULT_CURRENCY,
        items_snapshot=snapshot,
        address_snapshot=address_snapshot(address),
        billing_address_snapshot=address_snapshot(billing_address or address),
        guest_email=guest_email if isinstance(user, GuestUser) else "",
        guest_marketing_email=isinstance(user, GuestUser) and bool(marketing_email),
        guest_marketing_whatsapp=isinstance(user, GuestUser)
        and bool(marketing_whatsapp),
        subtotal=subtotal,
        discount=discount,
        delivery_fee=delivery_fee,
        tax=tax,
        total=total,
        expires_at=timezone.now() + timedelta(minutes=15),
    )


def preview_cart_promo(cart: Cart, code_value: str) -> dict[str, Any]:
    promo_code = PromoCode.objects.filter(code__iexact=code_value.strip()).first()
    if promo_code is None or not promo_code.is_valid_at():
        raise ValidationError({"promo_code": _("Promo code is invalid or expired.")})
    items = list(cart.items.all())
    if not items:
        raise ValidationError({"cart": _("Cart is empty.")})
    subtotal = sum(
        (item.product.default_price * item.quantity for item in items),
        Decimal("0"),
    )
    discount = (subtotal * promo_code.discount_percent / Decimal("100")).quantize(
        Decimal("0.01")
    )
    validate_totals(subtotal, discount)
    return {
        "promo_code": promo_code.code,
        "discount_percent": promo_code.discount_percent,
        "subtotal": subtotal,
        "discount": discount,
        "total": subtotal - discount,
        "currency": settings.DEFAULT_CURRENCY,
    }


def order_request_hash(quote_id: Any, notes: str) -> str:
    payload = json.dumps(
        {"quote_id": str(quote_id), "notes": notes},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def address_snapshot(address: Address) -> dict[str, Any]:
    area = address.area
    return {
        "recipient_name": address.recipient_name,
        "phone": address.phone,
        "area": area.name,
        "area_id": area.pk,
        "min_delivery_days": area.min_delivery_days,
        "max_delivery_days": area.max_delivery_days,
        "address_line": address.address_line,
        "building": address.building,
        "notes": address.notes,
    }


def product_snapshot_title(product: Product) -> str:
    return product.title or product.title_en or product.title_ar or ""  # type: ignore[attr-defined]


@transaction.atomic
def confirm_checkout(
    user: User | GuestUser,
    quote_id: Any,
    notes: str,
    idempotency_key: str,
) -> tuple[Order, bool]:
    request_hash = order_request_hash(quote_id, notes)
    user = lock_checkout_owner(user)
    owner = owner_filter(user)
    existing = Order.objects.filter(**owner, idempotency_key=idempotency_key).first()
    if existing:
        if existing.request_hash != request_hash:
            raise Conflict(
                {"idempotency_key": _("This key was used for another request.")}
            )
        return existing, False

    try:
        quote = (
            CheckoutQuote.objects.select_for_update(of=("self",))
            .select_related("address__area")
            .get(pk=quote_id, **owner)
        )
    except CheckoutQuote.DoesNotExist as exc:
        raise NotFound(_("Checkout quote does not exist.")) from exc
    if hasattr(quote, "order"):
        raise Conflict({"quote_id": _("This quote has already been confirmed.")})
    if quote.expires_at <= timezone.now():
        raise Conflict({"quote_id": _("Checkout quote has expired.")})
    if quote.currency != settings.DEFAULT_CURRENCY:
        raise Conflict(
            {"quote_id": _("Checkout currency changed. Request a new quote.")}
        )
    # Check the area that was actually quoted, not an address subsequently
    # edited to point to a different delivery area.
    area_id = quote.address_snapshot.get("area_id")
    if area_id is None and quote.address is not None:
        area_id = quote.address.area_id
    area = DeliveryArea.objects.select_for_update().filter(pk=area_id).first()
    if area is None or not area.is_active:
        field = "address_id" if isinstance(user, User) else "shipping_address"
        raise Conflict({field: _("Delivery area is no longer available.")})
    if quote.promo_code_id:
        promo_code = PromoCode.objects.select_for_update().get(pk=quote.promo_code_id)
        current_discount = (
            quote.subtotal * promo_code.discount_percent / Decimal("100")
        ).quantize(Decimal("0.01"))
        if (
            not promo_code.is_valid_at()
            or promo_code.code != quote.promo_code_snapshot
            or current_discount != quote.discount
        ):
            raise Conflict(
                {"promo_code": _("Promo code changed or expired. Request a new quote.")}
            )

    try:
        cart = Cart.objects.select_for_update().get(**owner)
    except Cart.DoesNotExist as exc:
        raise Conflict({"cart": _("Cart is empty.")}) from exc
    if cart.version != quote.cart_version:
        raise Conflict({"cart_version": _("Cart changed. Request a new quote.")})

    cart_items = list(cart.items.order_by("product_id"))
    products = {
        product.pk: product
        for product in Product.objects.select_for_update(of=("self",))
        .select_related("store", "category", "brand")
        .filter(pk__in=[item.product_id for item in cart_items])
        .order_by("pk")
    }
    quoted_items = {item["product_id"]: item for item in quote.items_snapshot}
    if set(quoted_items) != {item.product_id for item in cart_items}:
        raise Conflict(
            {"cart": _("Price or availability changed. Request a new quote.")}
        )
    for item in cart_items:
        product = products[item.product_id]
        quoted_item = quoted_items[item.product_id]
        if (
            not product.is_available_for_sale()
            or item.quantity > product.available_quantity
            or (product.sku or "") != quoted_item.get("sku", "")
            or product.default_price != Decimal(quoted_item["unit_price"])
            or item.quantity != quoted_item["quantity"]
            or product.default_price * item.quantity
            != Decimal(quoted_item["line_total"])
        ):
            raise Conflict(
                {"cart": _("Price or availability changed. Request a new quote.")}
            )

    for item in cart_items:
        product = products[item.product_id]
        product.reserved_quantity += item.quantity
        product.save(update_fields=["reserved_quantity", "updated_at"])

    shipping_snapshot = quote.address_snapshot
    if not shipping_snapshot and quote.address is not None:
        shipping_snapshot = address_snapshot(quote.address)
    order = Order.objects.create(
        **owner,
        quote=quote,
        currency=quote.currency,
        subtotal=quote.subtotal,
        promo_code=quote.promo_code_snapshot,
        discount=quote.discount,
        delivery_fee=quote.delivery_fee,
        tax=quote.tax,
        total=quote.total,
        address_snapshot=shipping_snapshot,
        billing_address_snapshot=quote.billing_address_snapshot or shipping_snapshot,
        guest_email=quote.guest_email,
        guest_marketing_email=quote.guest_marketing_email,
        guest_marketing_whatsapp=quote.guest_marketing_whatsapp,
        notes=notes,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
    )
    for item in cart_items:
        product = products[item.product_id]
        quoted_item = quoted_items[item.product_id]
        OrderItem.objects.create(
            order=order,
            product=product,
            sku_snapshot=product.sku or "",
            title_snapshot=quoted_item["title"],
            variant_label_snapshot=quoted_item.get("variant_label", ""),
            image_snapshot=quoted_item.get("image", ""),
            unit_price=product.default_price,
            quantity=item.quantity,
            line_total=product.default_price * item.quantity,
        )
    OrderEvent.objects.create(
        order=order,
        from_status="",
        to_status=Order.Status.CONFIRMED,
        actor=user if isinstance(user, User) else None,
    )
    cart.items.all().delete()
    bump_cart_version(cart)
    return order, True


@transaction.atomic
def cancel_order(order: Order, actor: User | None, reason: str = "") -> Order:
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status == Order.Status.CANCELLED:
        return order
    if order.status != Order.Status.CONFIRMED:
        raise Conflict({"status": _("Only confirmed orders can be cancelled.")})

    if (
        order.inventory_deducted
        or order.stock_released
        or order.payment_status != Order.PaymentStatus.PENDING
    ):
        raise Conflict({"cart": _("Inventory reservation is inconsistent.")})
    items = list(order.items.order_by("product_id"))
    products = {
        product.pk: product
        for product in Product.objects.select_for_update()
        .filter(pk__in=[item.product_id for item in items])
        .order_by("pk")
    }
    for item in items:
        product = products[item.product_id]
        if product.reserved_quantity < item.quantity:
            raise Conflict({"cart": _("Inventory reservation is inconsistent.")})
        product.reserved_quantity -= item.quantity
        product.save(update_fields=["reserved_quantity", "updated_at"])

    previous = order.status
    order.status = Order.Status.CANCELLED
    order.payment_status = Order.PaymentStatus.CANCELLED
    order.stock_released = True
    order.save(
        update_fields=["status", "payment_status", "stock_released", "updated_at"]
    )
    OrderEvent.objects.create(
        order=order,
        from_status=previous,
        to_status=order.status,
        actor=actor,
        reason=reason,
    )
    return order


@transaction.atomic
def transition_order(
    order: Order,
    actor: User,
    target: str,
    reason: str = "",
    shipping_company: str | None = None,
    tracking_number: str | None = None,
) -> Order:
    order = Order.objects.select_for_update().get(pk=order.pk)
    if ORDER_STATUS_TRANSITIONS.get(order.status) != target:
        raise Conflict({"status": _("Invalid order status transition.")})

    update_fields = ["status", "inventory_deducted", "updated_at"]
    if target == Order.Status.SHIPPED:
        if order.inventory_deducted or order.stock_released:
            raise Conflict({"cart": _("Inventory reservation is inconsistent.")})
        items = list(order.items.order_by("product_id"))
        products = {
            product.pk: product
            for product in Product.objects.select_for_update()
            .filter(pk__in=[item.product_id for item in items])
            .order_by("pk")
        }
        for item in items:
            product = products[item.product_id]
            if (
                product.reserved_quantity < item.quantity
                or product.stock_quantity < item.quantity
            ):
                raise Conflict({"cart": _("Inventory reservation is inconsistent.")})
            product.stock_quantity -= item.quantity
            product.reserved_quantity -= item.quantity
            product.save(
                update_fields=["stock_quantity", "reserved_quantity", "updated_at"]
            )
        order.inventory_deducted = True
        if shipping_company is not None:
            order.shipping_company = shipping_company.strip()
            update_fields.append("shipping_company")
        if tracking_number is not None:
            order.tracking_number = tracking_number.strip()
            update_fields.append("tracking_number")

    previous = order.status
    order.status = target
    order.save(update_fields=update_fields)
    OrderEvent.objects.create(
        order=order,
        from_status=previous,
        to_status=target,
        actor=actor,
        reason=reason,
    )
    return order


@transaction.atomic
def collect_payment(order: Order) -> Order:
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.payment_status == Order.PaymentStatus.COLLECTED:
        return order
    if order.status == Order.Status.CANCELLED:
        raise Conflict({"status": _("Cancelled orders cannot collect payment.")})
    if order.status not in PAYMENT_COLLECTION_STATUSES:
        raise Conflict(
            {
                "status": _(
                    "Payment can only be collected for shipped or delivered orders."
                )
            }
        )
    order.payment_status = Order.PaymentStatus.COLLECTED
    order.save(update_fields=["payment_status", "updated_at"])
    return order
