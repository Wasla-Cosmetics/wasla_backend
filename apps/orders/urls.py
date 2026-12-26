from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import (
    CartItemDetailView,
    CartItemListView,
    CartMergeView,
    CartPromoView,
    CartView,
    CheckoutConfirmView,
    CheckoutQuoteView,
    DeliveryAreaViewSet,
    OrderTrackingView,
    OrderViewSet,
)

router = SimpleRouter()
router.register("delivery-areas", DeliveryAreaViewSet, basename="delivery-areas")
router.register("orders", OrderViewSet, basename="orders")

urlpatterns = [
    path("orders/track/", OrderTrackingView.as_view(), name="orders-track"),
    path("", include(router.urls)),
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/items/", CartItemListView.as_view(), name="cart-items"),
    path("cart/items/<int:pk>/", CartItemDetailView.as_view(), name="cart-item"),
    path("cart/promo/", CartPromoView.as_view(), name="cart-promo"),
    path("cart/merge/", CartMergeView.as_view(), name="cart-merge"),
    path("checkout/quote/", CheckoutQuoteView.as_view(), name="checkout-quote"),
    path("checkout/confirm/", CheckoutConfirmView.as_view(), name="checkout-confirm"),
]
