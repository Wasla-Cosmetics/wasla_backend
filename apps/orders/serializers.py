import re
from decimal import Decimal
from typing import Any, cast

from django.conf import settings
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.request import Request

from apps.accounts.managers import normalize_phone_number
from apps.accounts.models import Address, GuestUser
from apps.catalog.models import Product

from .models import (
    Cart,
    CartItem,
    CheckoutQuote,
    DeliveryArea,
    Order,
    OrderEvent,
    OrderItem,
)


def absolute_media_url(request: Request | None, path: str) -> str:
    if not path:
        return ""
    if path.startswith(("http://", "https://")):
        return path
    media_url = settings.MEDIA_URL or ""
    if not media_url.startswith("/"):
        media_url = f"/{media_url}"
    url = f"{media_url.rstrip('/')}/{path.lstrip('/')}"
    if request is not None:
        return request.build_absolute_uri(url)
    return url


class DeliveryAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryArea
        fields = [
            "id",
            "name",
            "delivery_fee",
            "min_delivery_days",
            "max_delivery_days",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        min_days = attrs.get(
            "min_delivery_days",
            self.instance.min_delivery_days if self.instance else None,
        )
        max_days = attrs.get(
            "max_delivery_days",
            self.instance.max_delivery_days if self.instance else None,
        )
        if min_days is not None and max_days is not None and max_days < min_days:
            raise serializers.ValidationError(
                {
                    "max_delivery_days": _(
                        "Maximum delivery days cannot be less than minimum delivery days."
                    )
                }
            )
        return attrs


class CartItemSerializer(serializers.ModelSerializer):
    product_id = serializers.IntegerField(read_only=True)
    unit_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, source="product.default_price", read_only=True
    )
    line_total = serializers.SerializerMethodField()
    available_quantity = serializers.IntegerField(
        source="product.available_quantity", read_only=True
    )
    issues = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            "id",
            "product_id",
            "quantity",
            "unit_price",
            "line_total",
            "available_quantity",
            "issues",
        ]

    def get_line_total(self, obj: CartItem) -> Decimal:
        return obj.product.default_price * obj.quantity

    def get_issues(self, obj: CartItem) -> list[str]:
        issues = []
        if not obj.product.is_available_for_sale():
            issues.append("PRODUCT_UNAVAILABLE")
        if obj.quantity > obj.product.available_quantity:
            issues.append("INSUFFICIENT_STOCK")
        return issues


class CartSerializer(serializers.ModelSerializer):
    items = CartItemSerializer(many=True, read_only=True)
    subtotal = serializers.SerializerMethodField()
    currency = serializers.CharField(default=settings.DEFAULT_CURRENCY, read_only=True)
    issues = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ["id", "items", "subtotal", "currency", "issues", "version"]

    def get_subtotal(self, obj: Cart) -> Decimal:
        return sum(
            (item.product.default_price * item.quantity for item in obj.items.all()),
            Decimal("0"),
        )

    def get_issues(self, obj: Cart) -> list[str]:
        item_serializer = CartItemSerializer(context=self.context)
        return list(
            dict.fromkeys(
                issue
                for item in obj.items.all()
                for issue in item_serializer.get_issues(item)
            )
        )


class AddCartItemSerializer(serializers.Serializer):
    product_id = serializers.PrimaryKeyRelatedField(
        source="product", queryset=Product.objects.all()
    )
    quantity = serializers.IntegerField(min_value=1, max_value=2_147_483_647)


class UpdateCartItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=2_147_483_647)


class IdempotencyKeySerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        allow_blank=False,
    )


class CartPromoRequestSerializer(serializers.Serializer):
    code = serializers.CharField(
        max_length=50,
        trim_whitespace=True,
        allow_blank=False,
    )


class CartPromoResponseSerializer(serializers.Serializer):
    promo_code = serializers.CharField()
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2)
    discount = serializers.DecimalField(max_digits=12, decimal_places=2)
    total = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField()


class GuestCheckoutAddressSerializer(serializers.ModelSerializer):
    area_id = serializers.PrimaryKeyRelatedField(
        source="area", queryset=DeliveryArea.objects.filter(is_active=True)
    )

    class Meta:
        model = Address
        fields = [
            "recipient_name",
            "phone",
            "area_id",
            "address_line",
            "building",
            "notes",
        ]

    def validate_phone(self, value: str) -> str:
        phone = normalize_phone_number(value)
        if not re.fullmatch(r"\+?[0-9]+", phone):
            raise serializers.ValidationError(_("Enter a valid phone number."))
        return phone


class CheckoutQuoteRequestSerializer(serializers.Serializer):
    address_id = serializers.PrimaryKeyRelatedField(
        source="address", queryset=Address.objects.none(), required=False
    )
    billing_address_id = serializers.PrimaryKeyRelatedField(
        source="billing_address",
        queryset=Address.objects.none(),
        required=False,
        allow_null=True,
    )
    shipping_address = GuestCheckoutAddressSerializer(required=False)
    billing_address = GuestCheckoutAddressSerializer(
        source="guest_billing_address", required=False, allow_null=True
    )
    payment_method = serializers.ChoiceField(choices=[("cod", _("Cash on delivery"))])
    cart_version = serializers.IntegerField(min_value=1, max_value=2_147_483_647)
    promo_code = serializers.CharField(
        required=False,
        allow_blank=False,
        max_length=50,
        trim_whitespace=True,
    )
    marketing_email = serializers.BooleanField(required=False)
    marketing_whatsapp = serializers.BooleanField(required=False)
    guest_email = serializers.EmailField(
        required=False, allow_blank=True, max_length=254
    )

    def validate_guest_email(self, value: str) -> str:
        return value.strip().lower()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            address_field = cast(
                serializers.PrimaryKeyRelatedField, self.fields["address_id"]
            )
            address_field.queryset = Address.objects.filter(
                user=request.user, area__is_active=True
            )
            billing_field = cast(
                serializers.PrimaryKeyRelatedField, self.fields["billing_address_id"]
            )
            billing_field.queryset = Address.objects.filter(user=request.user)
            address_field.required = True

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        request = self.context["request"]
        if isinstance(request.user, GuestUser):
            for field in ("address_id", "billing_address_id"):
                if field in self.initial_data:
                    raise serializers.ValidationError(
                        {field: _("Use an inline address for guest checkout.")}
                    )
            if "shipping_address" not in attrs:
                raise serializers.ValidationError(
                    {"shipping_address": _("This field is required.")}
                )
            if attrs.get("marketing_email") and not attrs.get("guest_email"):
                raise serializers.ValidationError(
                    {"guest_email": _("Email is required for email marketing consent.")}
                )
            attrs["address"] = Address(**attrs.pop("shipping_address"))
            billing = attrs.pop("guest_billing_address", None)
            if billing is not None:
                attrs["billing_address"] = Address(**billing)
        else:
            if "guest_email" in self.initial_data:
                raise serializers.ValidationError(
                    {
                        "guest_email": _(
                            "Guest email is only accepted for guest checkout."
                        )
                    }
                )
            for field in ("shipping_address", "billing_address"):
                if field in self.initial_data:
                    raise serializers.ValidationError(
                        {field: _("Use a saved address for registered checkout.")}
                    )
        return attrs


class CheckoutQuoteSerializer(serializers.ModelSerializer):
    quote_id = serializers.UUIDField(source="id")
    promo_code = serializers.CharField(source="promo_code_snapshot", read_only=True)
    currency = serializers.CharField(default=settings.DEFAULT_CURRENCY, read_only=True)
    items = serializers.SerializerMethodField()

    class Meta:
        model = CheckoutQuote
        fields = [
            "quote_id",
            "expires_at",
            "items",
            "subtotal",
            "promo_code",
            "discount",
            "delivery_fee",
            "tax",
            "total",
            "currency",
            "cart_version",
            "address_snapshot",
            "billing_address_snapshot",
            "guest_email",
            "guest_marketing_email",
            "guest_marketing_whatsapp",
        ]

    def get_items(self, obj: CheckoutQuote) -> list[dict[str, Any]]:
        request = self.context.get("request")
        return [
            {
                **item,
                "image": absolute_media_url(request, item.get("image", "")),
                "variant_label": item.get("variant_label", ""),
                "unit_price": Decimal(item["unit_price"]),
                "line_total": Decimal(item["line_total"]),
            }
            for item in obj.items_snapshot
        ]


class CheckoutConfirmSerializer(serializers.Serializer):
    quote_id = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class OrderItemSerializer(serializers.ModelSerializer):
    image = serializers.SerializerMethodField()
    variant_label = serializers.CharField(
        source="variant_label_snapshot", read_only=True
    )

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product_id",
            "sku_snapshot",
            "title_snapshot",
            "variant_label",
            "image",
            "unit_price",
            "quantity",
            "line_total",
        ]

    def get_image(self, obj: OrderItem) -> str:
        request = self.context.get("request")
        return absolute_media_url(request, obj.image_snapshot)


class OrderEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderEvent
        fields = ["from_status", "to_status", "reason", "created_at"]


class OrderTrackingRequestSerializer(serializers.Serializer):
    number = serializers.UUIDField()
    phone = serializers.CharField(max_length=32)

    def validate_phone(self, value: str) -> str:
        phone = normalize_phone_number(value)
        if not re.fullmatch(r"\+?[0-9]+", phone):
            raise serializers.ValidationError(_("Enter a valid phone number."))
        return phone


class OrderTrackingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderEvent
        fields = ["to_status", "created_at"]


class OrderTrackingSerializer(serializers.ModelSerializer):
    events = OrderTrackingEventSerializer(many=True, read_only=True)
    min_delivery_days = serializers.IntegerField(
        source="address_snapshot.min_delivery_days", read_only=True, default=None
    )
    max_delivery_days = serializers.IntegerField(
        source="address_snapshot.max_delivery_days", read_only=True, default=None
    )

    class Meta:
        model = Order
        fields = [
            "number",
            "status",
            "shipping_company",
            "tracking_number",
            "min_delivery_days",
            "max_delivery_days",
            "events",
            "created_at",
            "updated_at",
        ]


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    events = OrderEventSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "number",
            "status",
            "payment_method",
            "payment_status",
            "currency",
            "subtotal",
            "promo_code",
            "discount",
            "delivery_fee",
            "tax",
            "total",
            "address_snapshot",
            "billing_address_snapshot",
            "guest_email",
            "guest_marketing_email",
            "guest_marketing_whatsapp",
            "shipping_company",
            "tracking_number",
            "notes",
            "items",
            "events",
            "created_at",
            "updated_at",
        ]


class OrderCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class OrderTransitionSerializer(serializers.Serializer):
    target_status = serializers.ChoiceField(
        choices=[
            Order.Status.PROCESSING,
            Order.Status.PACKED,
            Order.Status.SHIPPED,
            Order.Status.DELIVERED,
        ]
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)
    shipping_company = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )
    tracking_number = serializers.CharField(
        required=False, allow_blank=True, max_length=255
    )
