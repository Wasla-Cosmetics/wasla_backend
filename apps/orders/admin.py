from typing import Any, cast

from django.contrib import admin
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.template.response import TemplateResponse
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import APIException
from unfold.admin import ModelAdmin

from apps.accounts.models import User
from apps.core.exceptions import Conflict

from .models import (
    Cart,
    CheckoutQuote,
    DeliveryArea,
    Order,
    OrderEvent,
    OrderItem,
    PromoCode,
)
from .services import (
    ORDER_STATUS_TRANSITIONS,
    PAYMENT_COLLECTION_STATUSES,
    cancel_order,
    collect_payment,
    transition_order,
)

ORDER_TRANSITION_ACTIONS = {
    "start_processing": Order.Status.PROCESSING,
    "mark_packed": Order.Status.PACKED,
    "mark_shipped": Order.Status.SHIPPED,
    "mark_delivered": Order.Status.DELIVERED,
}
PAYMENT_ACTION = "mark_payment_collected"
CANCEL_ACTION = "cancel_confirmed"


def available_order_actions(status: str, payment_status: str) -> set[str]:
    actions = {
        action
        for action, target in ORDER_TRANSITION_ACTIONS.items()
        if ORDER_STATUS_TRANSITIONS.get(status) == target
    }
    if (
        status == Order.Status.CONFIRMED
        and payment_status == Order.PaymentStatus.PENDING
    ):
        actions.add(CANCEL_ACTION)
    if (
        status in PAYMENT_COLLECTION_STATUSES
        and payment_status == Order.PaymentStatus.PENDING
    ):
        actions.add(PAYMENT_ACTION)
    return actions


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
        "guest_id",
        "promo_code_snapshot",
        "discount",
        "total",
        "currency",
        "expires_at",
    ]
    search_fields = [
        "id",
        "user__phone",
        "address_snapshot__phone",
        "guest_email",
        "promo_code_snapshot",
    ]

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
class OrderAdmin(ModelAdmin):
    list_display = [
        "number",
        "customer_display",
        "status_display",
        "payment_status",
        "total",
        "currency",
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
        "address_snapshot__recipient_name",
        "address_snapshot__phone",
        "guest_email",
    ]
    readonly_fields = [
        "number",
        "user",
        "guest",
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
        "guest_email",
        "guest_marketing_email",
        "guest_marketing_whatsapp",
        "idempotency_key",
        "request_hash",
        "inventory_deducted",
        "stock_released",
        "created_at",
        "updated_at",
    ]
    inlines = [OrderItemInline, OrderEventInline]
    actions = [*ORDER_TRANSITION_ACTIONS, CANCEL_ACTION, PAYMENT_ACTION]
    list_before_template = "admin/orders/order/action_eligibility.html"

    class Media:
        js = ("admin/js/wasla-order-actions.js",)

    @admin.display(description=_("customer"), ordering="user")
    def customer_display(self, order: Order) -> str:
        if order.user_id is not None:
            return str(order.user)
        name = order.address_snapshot.get("recipient_name", "")
        return f'{name} ({_("guest")})' if name else str(_("guest"))

    @admin.display(description=_("Status"), ordering="status")
    def status_display(self, order: Order) -> SafeString:
        return format_html(
            '<span data-order-actions="{}">{}</span>',
            " ".join(
                sorted(available_order_actions(order.status, order.payment_status))
            ),
            order.get_status_display(),
        )

    def changelist_view(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        response = super().changelist_view(request, extra_context)
        if isinstance(response, TemplateResponse) and response.context_data:
            cl = response.context_data.get("cl")
            if cl is not None and cl.result_count > len(cl.result_list):
                # Evaluate the entire filtered result set for Django's select-all action.
                statuses = (
                    cl.queryset.order_by()
                    .values_list("status", "payment_status")
                    .distinct()
                )
                common = set(self.get_actions(request))
                for status, payment_status in statuses:
                    common.intersection_update(
                        available_order_actions(status, payment_status)
                    )
                    if not common:
                        break
                response.context_data["all_order_actions"] = " ".join(sorted(common))
        return response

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
        try:
            with transaction.atomic():
                for order in queryset.select_for_update(of=("self",)).order_by("pk"):
                    if target == Order.Status.CANCELLED:
                        if CANCEL_ACTION not in available_order_actions(
                            order.status, order.payment_status
                        ):
                            raise Conflict(
                                {"status": _("Only confirmed orders can be cancelled.")}
                            )
                        cancel_order(order, cast(User, request.user))
                    else:
                        transition_order(order, cast(User, request.user), target)
                    updated += 1
        except APIException:
            self.message_user(
                request,
                _(
                    "Order %(number)s cannot transition to %(status)s. No orders were changed."
                )
                % {"number": order.number, "status": Order.Status(target).label},
                level="error",
            )
            return
        if updated:
            self.message_user(
                request,
                _("Updated %(count)s order(s) to %(status)s.")
                % {"count": updated, "status": Order.Status(target).label},
            )

    @admin.action(
        permissions=["change"], description=_("Start processing selected orders")
    )
    def start_processing(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.PROCESSING)

    @admin.action(
        permissions=["change"], description=_("Mark selected orders as packed")
    )
    def mark_packed(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.PACKED)

    @admin.action(
        permissions=["change"], description=_("Mark selected orders as shipped")
    )
    def mark_shipped(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.SHIPPED)

    @admin.action(
        permissions=["change"], description=_("Mark selected orders as delivered")
    )
    def mark_delivered(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.DELIVERED)

    @admin.action(
        permissions=["change"], description=_("Cancel selected confirmed orders")
    )
    def cancel_confirmed(self, request: HttpRequest, queryset: QuerySet[Order]) -> None:
        self.transition_selected(request, queryset, Order.Status.CANCELLED)

    @admin.action(
        permissions=["change"],
        description=_("Mark payment collected for selected orders"),
    )
    def mark_payment_collected(
        self, request: HttpRequest, queryset: QuerySet[Order]
    ) -> None:
        updated = 0
        try:
            with transaction.atomic():
                for order in queryset.select_for_update(of=("self",)).order_by("pk"):
                    if PAYMENT_ACTION not in available_order_actions(
                        order.status, order.payment_status
                    ):
                        raise Conflict({"status": _("Payment cannot be collected.")})
                    collect_payment(order)
                    updated += 1
        except APIException:
            self.message_user(
                request,
                _(
                    "Payment for order %(number)s cannot be collected. No orders were changed."
                )
                % {"number": order.number},
                level="error",
            )
            return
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
