from typing import Any, cast

from django.db import transaction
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
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from apps.authentication.models import User
from apps.authentication.tokens import get_guest_token, get_guest_user

from .models import Address, CartItem, DeliveryArea, Order
from .serializers import (
    AddCartItemSerializer,
    AddressSerializer,
    CartSerializer,
    CheckoutConfirmSerializer,
    CheckoutQuoteRequestSerializer,
    CheckoutQuoteSerializer,
    DeliveryAreaSerializer,
    IdempotencyKeySerializer,
    OrderCancelSerializer,
    OrderSerializer,
    OrderTransitionSerializer,
    UpdateCartItemSerializer,
)
from .services import (
    add_cart_item,
    cancel_order,
    clear_cart,
    confirm_checkout,
    create_checkout_quote,
    get_cart,
    merge_guest_cart,
    remove_cart_item,
    transition_order,
    update_cart_item,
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


class AddressViewSet(ModelViewSet):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete"]

    def get_queryset(self) -> QuerySet[Address]:
        return Address.objects.filter(
            user=cast(User, self.request.user)
        ).select_related("area")

    @transaction.atomic
    def perform_destroy(self, instance: Address) -> None:
        user = instance.user
        User.objects.select_for_update().get(pk=user.pk)
        was_default = instance.is_default
        instance.delete()
        if was_default:
            replacement = (
                Address.objects.filter(user=user).order_by("-created_at").first()
            )
            if replacement:
                replacement.is_default = True
                replacement.save(update_fields=["is_default", "updated_at"])


class CartView(APIView):
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        cart = get_cart(request)
        return Response(CartSerializer(cart, context={"request": request}).data)

    def delete(self, request: Request) -> Response:
        cart = clear_cart(get_cart(request))
        return Response(CartSerializer(cart, context={"request": request}).data)


class CartItemListView(APIView):
    permission_classes = [AllowAny]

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


class CartMergeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        guest = get_guest_user(get_guest_token(request))
        if guest is None:
            raise AuthenticationFailed(_("A valid guest token is required."))
        cart = merge_guest_cart(cast(User, request.user), guest)
        return Response(CartSerializer(cart, context={"request": request}).data)


class CheckoutQuoteView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = CheckoutQuoteRequestSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        quote = create_checkout_quote(
            cast(User, request.user),
            serializer.validated_data["address"],
            serializer.validated_data["cart_version"],
            serializer.validated_data.get("promo_code", ""),
        )
        return Response(
            CheckoutQuoteSerializer(quote).data, status=status.HTTP_201_CREATED
        )


class CheckoutConfirmView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = CheckoutConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        checkout_idempotency_key = idempotency_key(request, required=True)
        order, created = confirm_checkout(
            cast(User, request.user),
            serializer.validated_data["quote_id"],
            serializer.validated_data.get("notes", ""),
            checkout_idempotency_key,
        )
        order = Order.objects.prefetch_related("items", "events").get(pk=order.pk)
        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class OrderViewSet(ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status"]

    def get_queryset(self) -> QuerySet[Order]:
        queryset = Order.objects.prefetch_related("items", "events")
        if self.request.user.is_staff and (
            self.request.user.has_perm("order.view_order")
            or self.request.user.has_perm("order.change_order")
        ):
            return queryset
        return queryset.filter(user=cast(User, self.request.user))

    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        serializer = OrderCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = self.get_object()
        if order.user_id != request.user.pk and not (
            request.user.is_staff and request.user.has_perm("order.change_order")
        ):
            raise PermissionDenied()
        order = cancel_order(
            order,
            cast(User, request.user),
            serializer.validated_data.get("reason", ""),
        )
        return Response(OrderSerializer(order).data)

    @action(detail=True, methods=["post"])
    def transition(self, request: Request, pk: Any = None) -> Response:
        if not (request.user.is_staff and request.user.has_perm("order.change_order")):
            raise NotFound(_("Order does not exist."))
        serializer = OrderTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = transition_order(
            self.get_object(),
            request.user,
            serializer.validated_data["target_status"],
            serializer.validated_data.get("reason", ""),
        )
        return Response(OrderSerializer(order).data)
