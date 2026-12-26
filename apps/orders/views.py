from secrets import compare_digest
from typing import Any, cast

from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import (
    AuthenticationFailed,
    NotFound,
    PermissionDenied,
)
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.accounts.managers import normalize_phone_number
from apps.accounts.models import GuestUser, User
from apps.accounts.tokens import get_guest_token, get_guest_user

from .models import CartItem, DeliveryArea, Order
from .serializers import (
    AddCartItemSerializer,
    CartPromoRequestSerializer,
    CartPromoResponseSerializer,
    CartSerializer,
    CheckoutConfirmSerializer,
    CheckoutQuoteRequestSerializer,
    CheckoutQuoteSerializer,
    DeliveryAreaSerializer,
    IdempotencyKeySerializer,
    OrderCancelSerializer,
    OrderSerializer,
    OrderTrackingRequestSerializer,
    OrderTrackingSerializer,
    OrderTransitionSerializer,
    UpdateCartItemSerializer,
)
from .services import (
    add_cart_item,
    cancel_order,
    clear_cart,
    collect_payment,
    confirm_checkout,
    create_checkout_quote,
    get_cart,
    merge_guest_cart,
    owner_filter,
    preview_cart_promo,
    remove_cart_item,
    transition_order,
    update_cart_item,
)
from .throttles import (
    CartRateThrottle,
    CheckoutRateThrottle,
    OrderTrackingIPThrottle,
    OrderTrackingNumberThrottle,
)


def idempotency_key(request: Request, *, required: bool) -> str:
    raw_key = request.headers.get("Idempotency-Key", "")
    if not raw_key.strip() and not required:
        return ""
    serializer = IdempotencyKeySerializer(data={"idempotency_key": raw_key})
    serializer.is_valid(raise_exception=True)
    return cast(str, serializer.validated_data["idempotency_key"])


class DeliveryAreaViewSet(ReadOnlyModelViewSet):
    queryset = DeliveryArea.objects.filter(is_active=True)
    serializer_class = DeliveryAreaSerializer
    permission_classes = [AllowAny]


class CartView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [CartRateThrottle]

    def get(self, request: Request) -> Response:
        cart = get_cart(request)
        return Response(CartSerializer(cart, context={"request": request}).data)

    def delete(self, request: Request) -> Response:
        cart = clear_cart(get_cart(request))
        return Response(CartSerializer(cart, context={"request": request}).data)


class CartItemListView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [CartRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = AddCartItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cart = add_cart_item(
            get_cart(request),
            serializer.validated_data["product"],
            serializer.validated_data["quantity"],
            idempotency_key(request, required=False),
        )
        return Response(
            CartSerializer(cart, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request: Request) -> Response:
        cart = clear_cart(get_cart(request))
        return Response(CartSerializer(cart, context={"request": request}).data)


class CartItemDetailView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [CartRateThrottle]

    def get_item(self, request: Request, pk: int) -> CartItem:
        cart = get_cart(request)
        try:
            return CartItem.objects.select_related("cart", "product").get(
                pk=pk, cart=cart
            )
        except CartItem.DoesNotExist as exc:
            raise NotFound(_("Cart item does not exist.")) from exc

    def patch(self, request: Request, pk: int) -> Response:
        item = self.get_item(request, pk)
        serializer = UpdateCartItemSerializer(item, data=request.data)
        serializer.is_valid(raise_exception=True)
        cart = update_cart_item(item, serializer.validated_data["quantity"])
        return Response(CartSerializer(cart, context={"request": request}).data)

    def delete(self, request: Request, pk: int) -> Response:
        cart = remove_cart_item(self.get_item(request, pk))
        return Response(CartSerializer(cart, context={"request": request}).data)


class CartPromoView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [CartRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = CartPromoRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cart = get_cart(request)
        promo_data = preview_cart_promo(cart, serializer.validated_data["code"])
        return Response(
            CartPromoResponseSerializer(promo_data).data,
            status=status.HTTP_200_OK,
        )


class CartMergeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [CartRateThrottle]

    def post(self, request: Request) -> Response:
        guest = get_guest_user(get_guest_token(request))
        if guest is None:
            raise AuthenticationFailed(_("A valid guest token is required."))
        cart = merge_guest_cart(cast(User, request.user), guest)
        return Response(CartSerializer(cart, context={"request": request}).data)


class IsCheckoutOwner(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        owner_filter(request.user)
        return True


class CheckoutQuoteView(APIView):
    permission_classes = [IsCheckoutOwner]
    throttle_classes = [CheckoutRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = CheckoutQuoteRequestSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data
        quote = create_checkout_quote(
            cast(User | GuestUser, request.user),
            validated_data["address"],
            validated_data["cart_version"],
            validated_data.get("promo_code", ""),
            validated_data.get("billing_address"),
            validated_data.get("marketing_email"),
            validated_data.get("marketing_whatsapp"),
            validated_data.get("guest_email", ""),
        )
        return Response(
            CheckoutQuoteSerializer(quote, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class CheckoutConfirmView(APIView):
    permission_classes = [IsCheckoutOwner]
    throttle_classes = [CheckoutRateThrottle]

    def post(self, request: Request) -> Response:
        serializer = CheckoutConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        checkout_idempotency_key = idempotency_key(request, required=True)
        order, created = confirm_checkout(
            cast(User | GuestUser, request.user),
            serializer.validated_data["quote_id"],
            serializer.validated_data.get("notes", ""),
            checkout_idempotency_key,
        )
        order = Order.objects.prefetch_related("items", "events").get(pk=order.pk)
        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class OrderTrackingView(APIView):
    # Tracking is independent of account/guest sessions. It never exposes the
    # owner-scoped order record, even when the lookup credentials match.
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [OrderTrackingIPThrottle, OrderTrackingNumberThrottle]

    def post(self, request: Request) -> Response:
        serializer = OrderTrackingRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = Order.objects.filter(number=serializer.validated_data["number"]).first()
        stored_phone = normalize_phone_number(
            str(order.address_snapshot.get("phone", "")) if order is not None else ""
        )
        if order is None or not compare_digest(
            stored_phone.encode(), serializer.validated_data["phone"].encode()
        ):
            raise NotFound(
                _("Order not found. Check the order number and phone number.")
            )
        return Response(
            OrderTrackingSerializer(order).data, headers={"Cache-Control": "no-store"}
        )


class OrderViewSet(ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [IsCheckoutOwner]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status", "number"]

    def can_manage_orders(self) -> bool:
        user = self.request.user
        return bool(
            isinstance(user, User)
            and user.is_staff
            and user.has_perm("orders.change_order")
        )

    def get_queryset(self) -> QuerySet[Order]:
        queryset = Order.objects.prefetch_related("items", "events")
        user = self.request.user
        if (
            isinstance(user, User)
            and user.is_staff
            and (
                user.has_perm("orders.view_order")
                or user.has_perm("orders.change_order")
            )
        ):
            return queryset
        return queryset.filter(**owner_filter(user))

    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        serializer = OrderCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = self.get_object()
        user = request.user
        owns_order = (
            order.guest_id == user.pk
            if isinstance(user, GuestUser)
            else order.user_id == user.pk
        )
        if not owns_order and not self.can_manage_orders():
            raise PermissionDenied()
        order = cancel_order(
            order,
            user if isinstance(user, User) else None,
            serializer.validated_data.get("reason", ""),
        )
        return Response(OrderSerializer(order, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def transition(self, request: Request, pk: Any = None) -> Response:
        if not self.can_manage_orders():
            raise NotFound(_("Order does not exist."))
        serializer = OrderTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = transition_order(
            self.get_object(),
            cast(User, request.user),
            serializer.validated_data["target_status"],
            serializer.validated_data.get("reason", ""),
            serializer.validated_data.get("shipping_company"),
            serializer.validated_data.get("tracking_number"),
        )
        return Response(OrderSerializer(order, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="collect-payment")
    def collect_payment(self, request: Request, pk: Any = None) -> Response:
        if not self.can_manage_orders():
            raise NotFound(_("Order does not exist."))
        order = collect_payment(self.get_object())
        return Response(OrderSerializer(order, context={"request": request}).data)
