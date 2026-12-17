from typing import Any

from django.db.models import F, Q
from django.db.models.query import QuerySet
from django_filters import rest_framework as filters

from apps.core.translation import get_localized_field_names
from apps.store.models import Branch, Brand, Category, Product


def filter_translated_field(
    queryset: QuerySet[Any], field_path: str, lookup_expr: str, value: Any
) -> QuerySet[Any]:
    query = Q()
    for localized_field in get_localized_field_names(field_path):
        query |= Q(**{f"{localized_field}__{lookup_expr}": value})

    return queryset.filter(query)


class TranslatedTitleFilterSet(filters.FilterSet):
    title = filters.CharFilter(method="filter_title")

    def filter_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="title",
            lookup_expr="icontains",
            value=value,
        )


class BrandFilter(TranslatedTitleFilterSet):
    class Meta:
        model = Brand
        fields: list[str] = []


class BranchFilter(TranslatedTitleFilterSet):
    brand_title = filters.CharFilter(method="filter_brand_title")

    def filter_brand_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="brand__title",
            lookup_expr="icontains",
            value=value,
        )

    class Meta:
        model = Branch
        fields = {"brand": ["exact"]}


class CategoryFilter(TranslatedTitleFilterSet):
    brand = filters.NumberFilter(field_name="branch__brand_id")
    branch_title = filters.CharFilter(method="filter_branch_title")
    brand_title = filters.CharFilter(method="filter_brand_title")

    def filter_branch_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="branch__title",
            lookup_expr="icontains",
            value=value,
        )

    def filter_brand_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="branch__brand__title",
            lookup_expr="icontains",
            value=value,
        )

    class Meta:
        model = Category
        fields = {"branch": ["exact"]}


class ProductFilter(TranslatedTitleFilterSet):
    q = filters.CharFilter(method="filter_query")
    branch = filters.NumberFilter(field_name="category__branch_id")
    brand = filters.NumberFilter(field_name="category__branch__brand_id")
    brand_id = filters.NumberFilter(field_name="category__branch__brand_id")
    category_id = filters.NumberFilter(field_name="category_id")
    min_price = filters.NumberFilter(field_name="default_price", lookup_expr="gte")
    max_price = filters.NumberFilter(field_name="default_price", lookup_expr="lte")
    in_stock = filters.BooleanFilter(method="filter_in_stock")
    sort = filters.ChoiceFilter(
        choices=(
            ("title", "title"),
            ("-title", "-title"),
            ("price", "price"),
            ("-price", "-price"),
            ("newest", "newest"),
        ),
        method="filter_sort",
    )
    category_title = filters.CharFilter(
        method="filter_category_title",
    )
    branch_title = filters.CharFilter(method="filter_branch_title")
    brand_title = filters.CharFilter(method="filter_brand_title")

    def filter_query(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        translated_fields = get_localized_field_names("title", "description")
        query = Q(sku__iexact=value) | Q(barcode__iexact=value)
        for field_name in translated_fields:
            query |= Q(**{f"{field_name}__icontains": value})
        return queryset.filter(query)

    def filter_in_stock(
        self, queryset: QuerySet[Any], name: str, value: bool
    ) -> QuerySet[Any]:
        if value:
            return queryset.filter(stock_quantity__gt=F("reserved_quantity"))
        return queryset.filter(stock_quantity=F("reserved_quantity"))

    def filter_sort(
        self, queryset: QuerySet[Any], name: str, value: str
    ) -> QuerySet[Any]:
        ordering = {
            "title": "title",
            "-title": "-title",
            "price": "default_price",
            "-price": "-default_price",
            "newest": "-created_at",
        }[value]
        return queryset.order_by(ordering, "id")

    def filter_category_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="category__title",
            lookup_expr="exact",
            value=value,
        )

    def filter_branch_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="category__branch__title",
            lookup_expr="icontains",
            value=value,
        )

    def filter_brand_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="category__branch__brand__title",
            lookup_expr="icontains",
            value=value,
        )

    class Meta:
        model = Product
        fields = {
            "category": ["exact"],
            "is_newest": ["exact"],
            "is_best_seller": ["exact"],
        }
