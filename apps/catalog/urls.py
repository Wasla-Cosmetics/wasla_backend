from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.catalog.views import (
    AdViewSet,
    BrandViewSet,
    CatalogSearchView,
    CategoryViewSet,
    ProductReviewViewSet,
    ProductViewSet,
    StoreViewSet,
    WishlistItemViewSet,
)

router = SimpleRouter()
router.register("ads", AdViewSet, basename="ads")
router.register("brands", BrandViewSet, basename="brands")
router.register("stores", StoreViewSet, basename="stores")
router.register("categories", CategoryViewSet, basename="categories")
router.register("products", ProductViewSet, basename="products")
router.register("reviews", ProductReviewViewSet, basename="reviews")
router.register("wishlist", WishlistItemViewSet, basename="wishlist")

urlpatterns = [
    path("", include(router.urls)),
    path("search/", CatalogSearchView.as_view(), name="catalog-search"),
]
