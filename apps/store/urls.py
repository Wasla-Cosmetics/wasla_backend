from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.store.views import (
    AdViewSet,
    BrandViewSet,
    CategoryViewSet,
    ProductReviewViewSet,
    ProductViewSet,
    StoreViewSet,
)

router = DefaultRouter()
router.register("ads", AdViewSet, basename="ads")
router.register("brands", BrandViewSet, basename="brands")
router.register("stores", StoreViewSet, basename="stores")
router.register("categories", CategoryViewSet, basename="categories")
router.register("products", ProductViewSet, basename="products")
router.register("reviews", ProductReviewViewSet, basename="reviews")

urlpatterns = [
    path("", include(router.urls)),
]
