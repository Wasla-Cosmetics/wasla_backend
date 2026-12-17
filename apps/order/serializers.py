from decimal import Decimal
from typing import Any, cast

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.authentication.models import User
from apps.store.models import Product
from apps.store.serializers import ProductSerializer

from .models import (
    Address,
    Cart,
    CartItem,
    CheckoutQuote,
    DeliveryArea,
    Order,
    OrderEvent,
    OrderItem,
)


class DeliveryAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryArea
        fields = ["id", "name", "delivery_fee"]


class AddressSerializer(serializers.ModelSerializer):
    area = DeliveryAreaSerializer(read_only=True)
    area_id = serializers.PrimaryKeyRelatedField(
        source="area",
        queryset=DeliveryArea.objects.filter(is_active=True),
        write_only=True,
    )

    class Meta:
        model = Address
        fields = [
            "id",
            "recipient_name",
            "phone",
            "area",
            "area_id",
            "address_line",
            "building",
            "notes",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (
            self.instance
            and self.instance.is_default
            and attrs.get("is_default") is False
        ):
            raise serializers.ValidationError(
                {
                    "is_default": _(
                        "Choose another default address before unsetting this one."
                    )
                }
            )
        return attrs

    @transaction.atomic
    def create(self, validated_data: dict[str, Any]) -> Address:
        user = cast(User, self.context["request"].user)
        User.objects.select_for_update().get(pk=user.pk)
        is_default = validated_data.get("is_default", False)
        if is_default or not Address.objects.filter(user=user).exists():
            for address in Address.objects.filter(user=user, is_default=True):
                address.is_default = False
                address.save(update_fields=["is_default", "updated_at"])
            validated_data["is_default"] = True
        return Address.objects.create(user=user, **validated_data)

    @transaction.atomic
    def update(self, instance: Address, validated_data: dict[str, Any]) -> Address:
        User.objects.select_for_update().get(pk=instance.user_id)
        if validated_data.get("is_default"):
            for address in Address.objects.filter(
                user=instance.user, is_default=True
            ).exclude(pk=instance.pk):
                address.is_default = False
                address.save(update_fields=["is_default", "updated_at"])
        return super().update(instance, validated_data)


class CartItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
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
            "product",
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
    currency = serializers.CharField(default="EGP", read_only=True)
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
    quantity = serializers.IntegerField(min_value=1)


class UpdateCartItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)


class IdempotencyKeySerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        allow_blank=False,
    )


class CheckoutQuoteRequestSerializer(serializers.Serializer):
    address_id = serializers.PrimaryKeyRelatedField(
        source="address", queryset=Address.objects.none()
    )
    payment_method = serializers.ChoiceField(choices=[("cod", _("Cash on delivery"))])
    cart_version = serializers.IntegerField(min_value=1)
    promo_code = serializers.CharField(
        required=False,
        allow_blank=False,
        max_length=50,
        trim_whitespace=True,
    )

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


class CheckoutQuoteSerializer(serializers.ModelSerializer):
    quote_id = serializers.UUIDField(source="id")
    promo_code = serializers.CharField(source="promo_code_snapshot", read_only=True)
    currency = serializers.CharField(default="EGP", read_only=True)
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
        ]

    def get_items(self, obj: CheckoutQuote) -> list[dict[str, Any]]:
        return [
            {
                **item,
                "unit_price": Decimal(item["unit_price"]),
                "line_total": Decimal(item["line_total"]),
            }
            for item in obj.items_snapshot
        ]


class CheckoutConfirmSerializer(serializers.Serializer):
    quote_id = serializers.UUIDField()
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product_id",
            "sku_snapshot",
            "title_snapshot",
            "unit_price",
            "quantity",
            "line_total",
        ]


class OrderEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderEvent
        fields = ["from_status", "to_status", "reason", "created_at"]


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
