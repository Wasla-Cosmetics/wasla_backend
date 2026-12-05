from typing import Any, cast

from django.db import IntegrityError, transaction
from django.db.models import Model, Q, QuerySet
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from apps.authentication.models import User
from apps.core.pagination import StandardPageNumberPagination
from apps.core.permissions import (
    CatalogModelPermissionsOrReadOnly,
    IsReviewOwnerOrAdminOrReadOnly,
)
from apps.core.serializers import AllLanguagesModelSerializer
from apps.store.filters import BranchFilter, BrandFilter, CategoryFilter, ProductFilter
from apps.store.models import Ad, Branch, Brand, Category, Product, ProductReview
from apps.store.search import hydrate_search_results, search_catalog
from apps.store.serializers import (
    AdSerializer,
    BranchSerializer,
    BrandSerializer,
    CatalogSearchQuerySerializer,
    CatalogSearchResultSerializer,
    CategorySerializer,
    ProductReviewSerializer,
    ProductSerializer,
)
from apps.store.throttles import CatalogSearchRateThrottle


class ReviewAlreadyExists(APIException):
    status_code = 409
    default_detail = {"product_id": _("You already reviewed this product.")}
    default_code = "review_already_exists"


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
    queryset = Ad.objects.all().order_by("id")
    serializer_class = AdSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]

    def get_queryset(self) -> QuerySet[Ad]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "store.view_ad"):
            return queryset
        now = timezone.now()
        return queryset.filter(is_active=True).filter(
            Q(starts_at__isnull=True) | Q(starts_at__lte=now),
            Q(ends_at__isnull=True) | Q(ends_at__gt=now),
        )


class BrandViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = BrandFilter

    def get_queryset(self) -> QuerySet[Brand]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "store.view_brand"):
            return queryset
        return queryset.filter(is_active=True)


class BranchViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = Branch.objects.select_related("brand")
    serializer_class = BranchSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = BranchFilter

    def get_queryset(self) -> QuerySet[Branch]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "store.view_branch"):
            return queryset
        return queryset.filter(brand__is_active=True)


class CategoryViewSet(ProtectedDestroyMixin, ModelViewSet):
    queryset = Category.objects.select_related("branch__brand")
    serializer_class = CategorySerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = CategoryFilter

    def get_queryset(self) -> QuerySet[Category]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "store.view_category"):
            return queryset
        return queryset.filter(is_active=True, branch__brand__is_active=True)


class ProductViewSet(ModelViewSet):
    queryset = (
        Product.objects.select_related("category__branch__brand")
        .prefetch_related("images")
        .order_by("title", "id")
    )
    serializer_class = ProductSerializer
    permission_classes = [CatalogModelPermissionsOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_class = ProductFilter

    def get_queryset(self) -> QuerySet[Product]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "store.view_product"):
            return queryset
        return queryset.filter(
            is_published=True,
            category__is_active=True,
            category__branch__brand__is_active=True,
        )


class ProductReviewViewSet(ModelViewSet):
    queryset = ProductReview.objects.select_related("product")
    serializer_class = ProductReviewSerializer
    permission_classes = [IsReviewOwnerOrAdminOrReadOnly]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["product"]

    def get_queryset(self) -> QuerySet[ProductReview]:
        queryset = super().get_queryset()
        if has_model_permission(self.request, "store.view_productreview"):
            return queryset
        return queryset.filter(
            product__is_published=True,
            product__category__is_active=True,
            product__category__branch__brand__is_active=True,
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
