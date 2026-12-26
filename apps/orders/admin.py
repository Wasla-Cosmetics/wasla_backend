from typing import cast

from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import APIException

from apps.accounts.models import User

from .models import (
    Cart,
    CheckoutQuote,
    DeliveryArea,
    Order,
    OrderEvent,
    OrderItem,
    PromoCode,
)
from .services import collect_payment, transition_order


@admin.register(DeliveryArea)
class DeliveryAreaAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "delivery_fee",
        "min_delivery_days",
        "max_delivery_days",
        "is_active",
    ]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = [
        "code",
        "discount_percent",
        "starts_at",
        "expires_at",
        "is_active",
    ]
    list_filter = ["is_active"]
    search_fields = ["code"]


@admin.register(CheckoutQuote)
class CheckoutQuoteAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user",
        "promo_code_snapshot",
        "discount",
        "total",
        "expires_at",
    ]
    search_fields = ["id", "user__phone", "promo_code_snapshot"]

    def get_readonly_fields(
        self, request: HttpRequest, obj: CheckoutQuote | None = None
    ) -> list[str]:
        return [field.name for field in self.model._meta.fields]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: CheckoutQuote | None = None
    ) -> bool:
        return False


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    can_delete = False

    def has_add_permission(
        self, request: HttpRequest, obj: Order | None = None
    ) -> bool:
        return False

    readonly_fields = [
        "product",
        "sku_snapshot",
        "title_snapshot",
        "variant_label_snapshot",
        "image_snapshot",
        "unit_price",
        "quantity",
        "line_total",
    ]


class OrderEventInline(admin.TabularInline):
    model = OrderEvent
    extra = 0
    can_delete = False
    readonly_fields = ["from_status", "to_status", "actor", "reason", "created_at"]

    def has_add_permission(
        self, request: HttpRequest, obj: Order | None = None
    ) -> bool:
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        "number",
        "user",
        "status",
        "payment_status",
        "total",
        "shipping_company",
        "tracking_number",
        "created_at",
    ]
    list_filter = ["status", "payment_status", "created_at"]
    search_fields = [
        "number",
        "tracking_number",
        "user__phone",
        "user__full_name",
    ]
    readonly_fields = [
        "number",
        "user",
        "quote",
        "status",
        "payment_status",
        "payment_method",
        "currency",
        "subtotal",
        "promo_code",
        "discount",
        "delivery_fee",
        "tax",
        "total",
        "address_snapshot",
        "billing_address_snapshot",
        "idempotency_key",
        "request_hash",
        "inventory_deducted",
        "stock_released",
        "created_at",
        "updated_at",
    ]
    inlines = [OrderItemInline, OrderEventInline]
    actions = [
        "start_processing",
        "mark_packed",
        "mark_shipped",
        "mark_delivered",
        "mark_payment_collected",
    ]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: Order | None = None
    ) -> bool:
        return False

    def get_object(
        self, request: HttpRequest, object_id: str, from_field: str | None = None
    ) -> Order | None:
        order = super().get_object(request, object_id, from_field)
        if order is not None and request.method == "POST":
            return Order.objects.select_for_update().filter(pk=order.pk).first()
        return order

    def transition_selected(
        self, request: HttpRequest, queryset: QuerySet[Order], target: str
    ) -> None:
        updated = 0
        for order in queryset:
            try:
                transition_order(order, cast(User, request.user), target)
            except APIException:
                self.message_user(
                    request,
                    _("Order %(number)s cannot transition to %(status)s.")
                    % {"number": order.number, "status": Order.Status(target).label},
                    level="error",
                )
            else:
                updated += 1
        if updated:
            self.message_user(
                request,
                _("Updated %(count)s order(s) to %(status)s.")
                % {"count": updated, "status": Order.Status(target).label},
            )

    @admin.action(description=_("Start processing selected orders"))
    def start_processing(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.PROCESSING)

    @admin.action(description=_("Mark selected orders as packed"))
    def mark_packed(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.PACKED)

    @admin.action(description=_("Mark selected orders as shipped"))
    def mark_shipped(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.SHIPPED)

    @admin.action(description=_("Mark selected orders as delivered"))
    def mark_delivered(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.DELIVERED)

    @admin.action(description=_("Mark payment collected for selected orders"))
    def mark_payment_collected(
        self, request: HttpRequest, queryset: QuerySet[Order]
    ) -> None:
        updated = 0
        for order in queryset:
            try:
                collect_payment(order)
            except APIException:
                self.message_user(
                    request,
                    _("Payment for order %(number)s cannot be collected.")
                    % {"number": order.number},
                    level="error",
                )
            else:
                updated += 1
        if updated:
            self.message_user(
                request,
                _("Marked payment collected for %(count)s order(s).")
                % {"count": updated},
            )


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ["id", "user", "guest_id", "version", "updated_at"]
    exclude = ("guest",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: Cart | None = None
    ) -> bool:
        return False

    def has_delete_permission(
        self, request: HttpRequest, obj: Cart | None = None
    ) -> bool:
        return False
