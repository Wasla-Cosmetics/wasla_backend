import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Address, GuestUser
from apps.catalog.models import Product
from apps.core.models import AuditLogMixin, TimeStampedModel


class DeliveryArea(TimeStampedModel):
    objects: ClassVar[models.Manager["DeliveryArea"]]

    name = models.CharField(_("name"), max_length=120, unique=True)
    delivery_fee = models.DecimalField(
        _("delivery fee"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    min_delivery_days = models.PositiveSmallIntegerField(
        _("minimum delivery days"),
        default=3,
        validators=[MinValueValidator(1)],
    )
    max_delivery_days = models.PositiveSmallIntegerField(
        _("maximum delivery days"),
        default=5,
        validators=[MinValueValidator(1)],
    )
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = _("delivery area")
        verbose_name_plural = _("delivery areas")
        constraints = [
            models.CheckConstraint(
                condition=Q(max_delivery_days__gte=models.F("min_delivery_days")),
                name="delivery_area_eta_range_valid",
            )
        ]

    def __str__(self) -> str:
        return self.name


class Cart(TimeStampedModel):
    objects: ClassVar[models.Manager["Cart"]]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        related_name="cart",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_("user"),
    )
    guest = models.OneToOneField(
        GuestUser,
        related_name="cart",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        verbose_name=_("guest"),
    )
    version = models.PositiveIntegerField(_("version"), default=1)

    class Meta:
        verbose_name = _("cart")
        verbose_name_plural = _("carts")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(user__isnull=False, guest__isnull=True)
                    | Q(user__isnull=True, guest__isnull=False)
                ),
                name="cart_has_exactly_one_owner",
            )
        ]

    def __str__(self) -> str:
        return f"Cart {self.pk}"


class CartItem(TimeStampedModel):
    objects: ClassVar[models.Manager["CartItem"]]

    cart = models.ForeignKey(
        Cart,
        related_name="items",
        on_delete=models.CASCADE,
        verbose_name=_("cart"),
    )
    product = models.ForeignKey(
        Product,
        related_name="cart_items",
        on_delete=models.CASCADE,
        verbose_name=_("product"),
    )
    quantity = models.PositiveIntegerField(
        _("quantity"), validators=[MinValueValidator(1)]
    )

    class Meta:
        ordering = ["id"]
        verbose_name = _("cart item")
        verbose_name_plural = _("cart items")
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "product"], name="unique_product_per_cart"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1), name="cart_item_quantity_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product} × {self.quantity}"


class CartOperation(AuditLogMixin, models.Model):
    cart = models.ForeignKey(Cart, related_name="operations", on_delete=models.CASCADE)
    key = models.CharField(max_length=255)
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cart", "key"], name="unique_cart_operation_key"
            )
        ]


class PromoCode(TimeStampedModel):
    objects: ClassVar[models.Manager["PromoCode"]]

    code = models.CharField(_("code"), max_length=50, unique=True)
    discount_percent = models.DecimalField(
        _("discount percent"),
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(100)],
    )
    starts_at = models.DateTimeField(_("starts at"), null=True, blank=True)
    expires_at = models.DateTimeField(_("expires at"), null=True, blank=True)
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        ordering = ["code"]
        verbose_name = _("promo code")
        verbose_name_plural = _("promo codes")
        constraints = [
            models.CheckConstraint(
                condition=Q(discount_percent__gt=0, discount_percent__lte=100),
                name="promo_code_discount_percent_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(starts_at__isnull=True)
                    | Q(expires_at__isnull=True)
                    | Q(expires_at__gt=models.F("starts_at"))
                ),
                name="promo_code_time_window_valid",
            ),
        ]

    def clean(self) -> None:
        super().clean()
        self.code = self.code.strip().upper()
        if self.starts_at and self.expires_at and self.expires_at <= self.starts_at:
            raise ValidationError(
                {"expires_at": _("Promo code expiry must be after its start time.")}
            )

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def is_valid_at(self, at: datetime | None = None) -> bool:
        current_time = at or timezone.now()
        return bool(
            self.is_active
            and (self.starts_at is None or self.starts_at <= current_time)
            and (self.expires_at is None or self.expires_at > current_time)
        )

    def __str__(self) -> str:
        return self.code


class CheckoutQuote(TimeStampedModel):
    objects: ClassVar[models.Manager["CheckoutQuote"]]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="checkout_quotes",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    guest = models.ForeignKey(
        GuestUser,
        related_name="checkout_quotes",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("guest"),
    )
    address = models.ForeignKey(
        Address, on_delete=models.PROTECT, null=True, blank=True
    )
    promo_code = models.ForeignKey(
        PromoCode,
        related_name="checkout_quotes",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    promo_code_snapshot = models.CharField(max_length=50, blank=True)
    cart_version = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="EGP", editable=False)
    items_snapshot = models.JSONField()
    address_snapshot = models.JSONField(default=dict)
    billing_address_snapshot = models.JSONField(default=dict, blank=True)
    guest_email = models.EmailField(_("guest email"), blank=True)
    guest_marketing_email = models.BooleanField(
        _("guest email marketing consent"), default=False
    )
    guest_marketing_whatsapp = models.BooleanField(
        _("guest WhatsApp marketing consent"), default=False
    )
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0")
    )
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    total = models.DecimalField(max_digits=12, decimal_places=2)
    expires_at = models.DateTimeField()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("checkout quote")
        verbose_name_plural = _("checkout quotes")
        indexes = [
            models.Index(fields=["expires_at"], name="checkout_quote_expires_at_idx"),
        ]
        constraints = [
            # Expired guest sessions may be deleted without deleting the quote.
            models.CheckConstraint(
                condition=(
                    Q(user__isnull=False, guest__isnull=True, address__isnull=False)
                    | Q(user__isnull=True, address__isnull=True)
                ),
                name="checkout_quote_owner_valid",
            )
        ]


class Order(TimeStampedModel):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", _("Confirmed")
        PROCESSING = "processing", _("Processing")
        PACKED = "packed", _("Packed")
        SHIPPED = "shipped", _("Shipped")
        DELIVERED = "delivered", _("Delivered")
        CANCELLED = "cancelled", _("Cancelled")

    class PaymentStatus(models.TextChoices):
        PENDING = "pending", _("Pending")
        COLLECTED = "collected", _("Collected")
        CANCELLED = "cancelled", _("Cancelled")

    objects: ClassVar[models.Manager["Order"]]

    number = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="orders",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        verbose_name=_("customer"),
    )
    guest = models.ForeignKey(
        GuestUser,
        related_name="orders",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("guest"),
    )
    quote = models.OneToOneField(
        CheckoutQuote,
        related_name="order",
        on_delete=models.PROTECT,
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.CONFIRMED
    )
    payment_method = models.CharField(max_length=8, default="cod", editable=False)
    payment_status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING,
    )
    currency = models.CharField(max_length=3, default="EGP", editable=False)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    promo_code = models.CharField(max_length=50, blank=True)
    discount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0")
    )
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2)
    tax = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    address_snapshot = models.JSONField()
    billing_address_snapshot = models.JSONField(default=dict, blank=True)
    guest_email = models.EmailField(_("guest email"), blank=True)
    guest_marketing_email = models.BooleanField(
        _("guest email marketing consent"), default=False
    )
    guest_marketing_whatsapp = models.BooleanField(
        _("guest WhatsApp marketing consent"), default=False
    )
    shipping_company = models.CharField(max_length=255, blank=True)
    tracking_number = models.CharField(max_length=255, blank=True, db_index=True)
    notes = models.TextField(blank=True)
    idempotency_key = models.CharField(max_length=255)
    request_hash = models.CharField(max_length=64)
    inventory_deducted = models.BooleanField(default=False)
    stock_released = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = _("order")
        verbose_name_plural = _("orders")
        indexes = [
            models.Index(fields=["status"], name="order_status_idx"),
            models.Index(fields=["payment_status"], name="order_payment_status_idx"),
            models.Index(fields=["created_at"], name="order_created_at_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "idempotency_key"],
                name="unique_order_idempotency_key_per_user",
            ),
            models.UniqueConstraint(
                fields=["guest", "idempotency_key"],
                name="unique_order_idempotency_key_per_guest",
            ),
            models.CheckConstraint(
                condition=Q(user__isnull=True) | Q(guest__isnull=True),
                name="order_owner_not_both",
            ),
        ]

    def __str__(self) -> str:
        return str(self.number)


class OrderItem(AuditLogMixin, models.Model):
    objects: ClassVar[models.Manager["OrderItem"]]

    order = models.ForeignKey(
        Order,
        related_name="items",
        on_delete=models.CASCADE,
        verbose_name=_("order"),
    )
    product = models.ForeignKey(
        Product,
        related_name="order_items",
        on_delete=models.PROTECT,
        verbose_name=_("product"),
    )
    sku_snapshot = models.CharField(max_length=64, blank=True)
    title_snapshot = models.CharField(max_length=255)
    variant_label_snapshot = models.CharField(max_length=120, blank=True)
    image_snapshot = models.CharField(max_length=255, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]
        verbose_name = _("order item")
        verbose_name_plural = _("order items")
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=1), name="order_item_quantity_positive"
            )
        ]

    def __str__(self) -> str:
        return f"{self.title_snapshot} × {self.quantity}"


class OrderEvent(AuditLogMixin, models.Model):
    objects: ClassVar[models.Manager["OrderEvent"]]

    order = models.ForeignKey(Order, related_name="events", on_delete=models.CASCADE)
    from_status = models.CharField(max_length=16)
    to_status = models.CharField(max_length=16)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="order_events",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = _("order event")
        verbose_name_plural = _("order events")
