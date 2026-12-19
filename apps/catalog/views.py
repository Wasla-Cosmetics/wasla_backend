from typing import Any, cast

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Model, QuerySet
from django.db.models.deletion import ProtectedError
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from apps.accounts.models import User
from apps.catalog.filters import BrandFilter, CategoryFilter, ProductFilter, StoreFilter
from apps.catalog.models import (
    Ad,
    Brand,
    Category,
    Product,
    ProductReview,
    Store,
    WishlistItem,
    category_ids_with_published_store,
)
from apps.catalog.search import hydrate_search_results, search_catalog
from apps.catalog.serializers import (
    AdSerializer,
    BrandSerializer,
    CatalogSearchQuerySerializer,
    CatalogSearchResultSerializer,
    CategorySerializer,
    ProductReviewSerializer,
    ProductSerializer,
    StoreSerializer,
    WishlistItemSerializer,
)
from apps.catalog.throttles import CatalogSearchRateThrottle
from apps.core.pagination import StandardPageNumberPagination
from apps.core.permissions import (
    CatalogModelPermissionsOrReadOnly,
    IsReviewOwnerOrAdminOrReadOnly,
)
from apps.core.serializers import AllLanguagesModelSerializer


class ReviewAlreadyExists(APIException):
    status_code = 409
    default_detail = {"product_id": _("You already reviewed this product.")}
    default_code = "review_already_exists"


class WishlistItemAlreadyExists(APIException):
    status_code = 409
    default_detail = {"product_id": _("This product is already in your wishlist.")}
    default_code = "wishlist_item_exists"


class CatalogResourceInUse(APIException):
    status_code = 409
    default_detail = _("This catalog resource is in use and cannot be deleted.")
    default_code = "catalog_resource_in_use"


class ProtectedDestroyMixin:
    def perform_destroy(self, instance: Model) -> None:
        try:
            instance.delete()
        except ProtectedError as exc:
            raise CatalogResourceInUse() from exc


class CatalogSearchPagination(StandardPageNumberPagination):
    max_page_size = 50


def has_model_permission(request: Request, permission: str) -> bool:
    checker = getattr(request.user, "has_perm", None)
    return bool(checker and checker(permission))


class CatalogSearchView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [CatalogSearchRateThrottle]
    pagination_class = CatalogSearchPagination

    def get(self, request: Request) -> Response:
        query_serializer = CatalogSearchQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        search_rows = search_catalog(
            query_serializer.validated_data["q"],
            query_serializer.validated_data["types"],
        )

        paginator = self.pagination_class()
        page: list[Any] | None = paginator.paginate_queryset(
            search_rows, request, view=self
        )
        if page is None:
            raise AssertionError("Catalog search pagination must be enabled.")
        results = hydrate_search_results(page)
        serializer = CatalogSearchResultSerializer(
            results,
            many=True,
            context={
                "request": request,
                "view": self,
                "include_all_languages": (
                    request.headers.get("Accept-Language", "").strip().lower()
                    == AllLanguagesModelSerializer.all_languages_header_value
                ),
            },
        )
        return paginator.get_paginated_response(serializer.data)


class AdViewSet(ModelViewSet):
    queryset = Ad.objects.all().order_by("position", "id")
    serializer_class = AdSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["placement"]

    def get_queryset(self) -> QuerySet[Ad]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "catalog.view_ad"):
            return queryset
        return queryset.filter(Ad.currently_published_q())


class BrandViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = BrandFilter

    def get_queryset(self) -> QuerySet[Brand]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "catalog.view_brand"):
            return queryset
        return queryset.filter(Brand.currently_published_q())


class StoreViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = Store.objects.all()
    serializer_class = StoreSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = StoreFilter

    def get_queryset(self) -> QuerySet[Store]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "catalog.view_store"):
            return queryset
        return queryset.filter(Store.currently_published_q())


class CategoryViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = Category.objects.prefetch_related("stores")
    serializer_class = CategorySerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = CategoryFilter

    def get_queryset(self) -> QuerySet[Category]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "catalog.view_category"):
            return queryset
        return queryset.filter(
            Category.currently_published_q(),
            pk__in=category_ids_with_published_store(),
        )


class ProductViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = (
        Product.objects.select_related("category", "brand")
        .prefetch_related("images", "category__stores")
        .order_by("title", "id")
    )
    serializer_class = ProductSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = ProductFilter

    def get_queryset(self) -> QuerySet[Product]:
        queryset = (
            super()
            .get_queryset()
            .annotate(
                average_rating=Avg("reviews__rating"),
                reviews_count=Count("reviews"),
            )
        )
        if self.action in {"retrieve", "update", "partial_update"}:
            queryset = queryset.select_related("variant_parent").prefetch_related(
                "variants",
                "variant_parent__variants",
            )
        if has_model_permission(self.request, "catalog.view_product"):
            return queryset
        return queryset.filter(
            Product.currently_published_q(),
            Category.currently_published_q("category"),
            Brand.currently_published_q("brand"),
            category_id__in=category_ids_with_published_store(),
        )

    @action(detail=True, methods=["get"])
    def related(self, request: Request, pk: Any = None) -> Response:
        product = self.get_object()
        related_products = (
            self.get_queryset()
            .filter(category_id=product.category_id)
            .exclude(pk=product.pk)
            .order_by("-is_featured", "title", "id")[:8]
        )
        serializer = self.get_serializer(related_products, many=True)
        return Response(serializer.data)


class ProductReviewViewSet(ModelViewSet):
    queryset = ProductReview.objects.select_related("product", "user")
    serializer_class = ProductReviewSerializer
    permission_classes = [IsReviewOwnerOrAdminOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["product"]

    def get_queryset(self) -> QuerySet[ProductReview]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "catalog.view_productreview"):
            return queryset
        return queryset.filter(
            Product.currently_published_q("product"),
            Category.currently_published_q("product__category"),
            Brand.currently_published_q("product__brand"),
            product__category_id__in=category_ids_with_published_store(),
        )

    def perform_create(self, serializer: BaseSerializer[Any]) -> None:
        user = cast(User, self.request.user)
        try:
            with transaction.atomic():
                serializer.save(user=user)
        except IntegrityError as exc:
            product = serializer.validated_data["product"]
            if ProductReview._base_manager.filter(
                product=product,
                user=user,
            ).exists():
                raise ReviewAlreadyExists() from exc
            raise


class WishlistItemViewSet(ModelViewSet):
    queryset = WishlistItem.objects.select_related(
        "product__category", "product__brand"
    ).prefetch_related("product__images", "product__category__stores")
    serializer_class = WishlistItemSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self) -> QuerySet[WishlistItem]:
        return super().get_queryset().filter(user=cast(User, self.request.user))

    def perform_create(self, serializer: BaseSerializer[Any]) -> None:
        user = cast(User, self.request.user)
        try:
            with transaction.atomic():
                serializer.save(user=user)
        except IntegrityError as exc:
            product = serializer.validated_data["product"]
            if WishlistItem.objects.filter(product=product, user=user).exists():
                raise WishlistItemAlreadyExists() from exc
            raise
