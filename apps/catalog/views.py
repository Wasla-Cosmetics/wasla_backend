from typing import Any, cast

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Model, Prefetch, QuerySet
from django.db.models.deletion import ProtectedError
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, NotFound, ValidationError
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


class CatalogWriteMixin:
    @transaction.atomic
    def perform_create(self, serializer: BaseSerializer[Any]) -> None:
        serializer.save()

    @transaction.atomic
    def perform_update(self, serializer: BaseSerializer[Any]) -> None:
        serializer.save()

    def perform_destroy(self, instance: Model) -> None:
        try:
            instance.delete()
        except ProtectedError as exc:
            raise CatalogResourceInUse() from exc


class CatalogSearchPagination(StandardPageNumberPagination):
    max_page_size = 50


def save_unique_product_entry(
    serializer: BaseSerializer[Any],
    user: User,
    conflict_exception: type[APIException],
) -> None:
    try:
        with transaction.atomic():
            serializer.save(user=user)
    except IntegrityError as exc:
        model = cast(Any, serializer).Meta.model
        product = serializer.validated_data["product"]
        if model._base_manager.filter(product=product, user=user).exists():
            raise conflict_exception() from exc
        raise


def has_model_permission(request: Request, permission: str) -> bool:
    checker = getattr(request.user, "has_perm", None)
    return bool(
        getattr(request.user, "is_staff", False) and checker and checker(permission)
    )


def can_access_unpublished(request: Request, model_name: str) -> bool:
    permission = {
        "PUT": "change",
        "PATCH": "change",
        "DELETE": "delete",
    }.get(request.method or "", "view")
    return has_model_permission(request, f"catalog.{permission}_{model_name}") or (
        permission != "view"
        and has_model_permission(request, f"catalog.view_{model_name}")
    )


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
                    AllLanguagesModelSerializer.wants_all_languages(request)
                ),
            },
        )
        return paginator.get_paginated_response(serializer.data)


class AdViewSet(CatalogWriteMixin, ModelViewSet):
    queryset = Ad.objects.all().order_by("position", "id")
    serializer_class = AdSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["placement"]

    def get_queryset(self) -> QuerySet[Ad]:
        queryset = super().get_queryset()
        if can_access_unpublished(self.request, "ad"):
            return queryset
        return queryset.filter(Ad.currently_published_q())


class BrandViewSet(CatalogWriteMixin, ModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = BrandFilter

    def get_queryset(self) -> QuerySet[Brand]:
        queryset = super().get_queryset()
        if can_access_unpublished(self.request, "brand"):
            return queryset
        return queryset.filter(Brand.currently_published_q())


class StoreViewSet(CatalogWriteMixin, ModelViewSet):
    queryset = Store.objects.all()
    serializer_class = StoreSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = StoreFilter

    def get_queryset(self) -> QuerySet[Store]:
        queryset = super().get_queryset()
        if can_access_unpublished(self.request, "store"):
            return queryset
        return queryset.filter(Store.currently_published_q())


class CategoryViewSet(CatalogWriteMixin, ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = CategoryFilter

    def get_queryset(self) -> QuerySet[Category]:
        queryset = super().get_queryset()
        if can_access_unpublished(self.request, "category"):
            return queryset
        return queryset.filter(Category.currently_published_q())


class ProductViewSet(CatalogWriteMixin, ModelViewSet):
    queryset = (
        Product.objects.select_related("store", "category", "brand")
        .prefetch_related("images")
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
            queryset = queryset.select_related(
                "variant_parent__store",
                "variant_parent__category",
                "variant_parent__brand",
            ).prefetch_related(
                Prefetch(
                    "variants",
                    queryset=Product.objects.select_related(
                        "store", "category", "brand"
                    ),
                ),
                Prefetch(
                    "variant_parent__variants",
                    queryset=Product.objects.select_related(
                        "store", "category", "brand"
                    ),
                ),
            )
        if can_access_unpublished(self.request, "product"):
            return queryset
        return queryset.filter(
            Product.currently_published_q(),
            Category.currently_published_q("category"),
            Brand.currently_published_q("brand"),
            Store.currently_published_q("store"),
        )

    def perform_create(self, serializer: BaseSerializer[Any]) -> None:
        self.save_product(serializer)

    def perform_update(self, serializer: BaseSerializer[Any]) -> None:
        self.save_product(serializer)

    def save_product(self, serializer: BaseSerializer[Any]) -> None:
        try:
            with transaction.atomic():
                serializer.save()
        except IntegrityError as exc:
            sku = serializer.validated_data.get("sku")
            if sku:
                matches = Product.objects.filter(sku__iexact=sku)
                if serializer.instance is not None:
                    matches = matches.exclude(pk=serializer.instance.pk)
                if matches.exists():
                    raise ValidationError(
                        {"sku": _("A product with this SKU already exists.")}
                    ) from exc
            raise

    @transaction.atomic
    def update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        # Lock before re-reading stock and publication fields for validation.
        product = self.get_object()
        if not Product.objects.select_for_update().filter(pk=product.pk).first():
            raise NotFound()
        return super().update(request, *args, **kwargs)

    @action(detail=True, methods=["get"])
    def related(self, request: Request, pk: Any = None) -> Response:
        product = self.get_object()
        related_products = list(
            self.get_queryset()
            .filter(category_id=product.category_id)
            .exclude(pk=product.pk)
            .order_by("-is_featured", "title", "id")[:8]
        )
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(related_products, request, view=self)
        if page is None:
            raise AssertionError("Related products pagination must be enabled.")
        serializer = self.get_serializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class ProductReviewViewSet(ModelViewSet):
    queryset = ProductReview.objects.select_related("product", "user")
    serializer_class = ProductReviewSerializer
    permission_classes = [IsAuthenticated, IsReviewOwnerOrAdminOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["product"]

    def get_queryset(self) -> QuerySet[ProductReview]:
        queryset = super().get_queryset()
        if can_access_unpublished(self.request, "productreview"):
            return queryset
        return queryset.filter(
            Product.currently_published_q("product"),
            Category.currently_published_q("product__category"),
            Brand.currently_published_q("product__brand"),
            Store.currently_published_q("product__store"),
        )

    def perform_create(self, serializer: BaseSerializer[Any]) -> None:
        save_unique_product_entry(
            serializer,
            cast(User, self.request.user),
            ReviewAlreadyExists,
        )

    @transaction.atomic
    def perform_update(self, serializer: BaseSerializer[Any]) -> None:
        serializer.save()


class WishlistItemViewSet(ModelViewSet):
    queryset = WishlistItem.objects.all()
    serializer_class = WishlistItemSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self) -> QuerySet[WishlistItem]:
        return super().get_queryset().filter(user=cast(User, self.request.user))

    def perform_create(self, serializer: BaseSerializer[Any]) -> None:
        save_unique_product_entry(
            serializer,
            cast(User, self.request.user),
            WishlistItemAlreadyExists,
        )
