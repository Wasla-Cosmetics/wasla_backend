from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AddressViewSet,
    CartItemDetailView,
    CartItemListView,
    CartMergeView,
    CartView,
    CheckoutConfirmView,
    CheckoutQuoteView,
    DeliveryAreaViewSet,
    OrderViewSet,
)

router = DefaultRouter()
router.register("addresses", AddressViewSet, basename="addresses")
router.register("delivery-areas", DeliveryAreaViewSet, basename="delivery-areas")
router.register("orders", OrderViewSet, basename="orders")

urlpatterns = [
    path("", include(router.urls)),
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/items/", CartItemListView.as_view(), name="cart-items"),
    path("cart/items/<int:pk>/", CartItemDetailView.as_view(), name="cart-item"),
    path("cart/merge/", CartMergeView.as_view(), name="cart-merge"),
    path("checkout/quote/", CheckoutQuoteView.as_view(), name="checkout-quote"),
    path("checkout/confirm/", CheckoutConfirmView.as_view(), name="checkout-confirm"),
]
