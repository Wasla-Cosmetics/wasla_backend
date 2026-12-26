from typing import Any

from django import forms
from django.db.models import F, Q
from django.db.models.query import QuerySet
from django_filters import rest_framework as filters
from django_filters.widgets import CSVWidget

from apps.catalog.models import Brand, Category, Product, Store
from apps.core.translation import get_localized_field_names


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


class StoreFilter(TranslatedTitleFilterSet):
    class Meta:
        model = Store
        fields: list[str] = []


class CategoryFilter(TranslatedTitleFilterSet):
    parent = filters.NumberFilter(field_name="parent_id")
    root = filters.BooleanFilter(method="filter_root")

    def filter_root(
        self, queryset: QuerySet[Any], name: str, value: bool
    ) -> QuerySet[Any]:
        if value:
            return queryset.filter(parent__isnull=True)
        return queryset.filter(parent__isnull=False)

    class Meta:
        model = Category
        fields: list[str] = []


class RepeatedValueWidget(CSVWidget):
    """Read repeated query parameters without splitting titles on commas."""

    def value_from_datadict(self, data: Any, files: Any, name: str) -> list[str]:
        if hasattr(data, "getlist"):
            values = data.getlist(name)
        else:
            values = data.get(name, [])
            if not isinstance(values, list):
                values = [values]
        return [str(value).strip() for value in values if str(value).strip()]


class IDListWidget(RepeatedValueWidget):
    def value_from_datadict(self, data: Any, files: Any, name: str) -> list[str]:
        return [
            part.strip()
            for value in super().value_from_datadict(data, files, name)
            for part in value.split(",")
        ]


class IntegerListFilter(filters.BaseInFilter):
    field_class = forms.IntegerField


class TitleListFilter(filters.BaseInFilter, filters.CharFilter):
    pass


class ProductFilter(TranslatedTitleFilterSet):
    q = filters.CharFilter(method="filter_query")
    store = filters.NumberFilter(field_name="store_id")
    brand = IntegerListFilter(field_name="brand_id", widget=IDListWidget, min_value=1)
    brand_id = IntegerListFilter(
        field_name="brand_id", widget=IDListWidget, min_value=1
    )
    category = IntegerListFilter(
        method="filter_category", widget=IDListWidget, min_value=1
    )
    category_id = IntegerListFilter(
        method="filter_category", widget=IDListWidget, min_value=1
    )
    min_price = filters.NumberFilter(field_name="default_price", lookup_expr="gte")
    max_price = filters.NumberFilter(field_name="default_price", lookup_expr="lte")
    in_stock = filters.BooleanFilter(method="filter_in_stock")
    on_sale = filters.BooleanFilter(method="filter_on_sale")
    sort = filters.ChoiceFilter(
        choices=(
            ("title", "title"),
            ("-title", "-title"),
            ("price", "price"),
            ("-price", "-price"),
            ("newest", "newest"),
            ("featured", "featured"),
        ),
        method="filter_sort",
    )
    category_title = TitleListFilter(
        method="filter_category_title",
        widget=RepeatedValueWidget,
    )
    store_title = filters.CharFilter(method="filter_store_title")
    brand_title = TitleListFilter(
        method="filter_brand_title",
        widget=RepeatedValueWidget,
    )

    def filter_query(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        translated_fields = get_localized_field_names("title", "description")
        query = Q(sku__iexact=value) | Q(barcode__iexact=value)
        for field_name in translated_fields:
            query |= Q(**{f"{field_name}__icontains": value})
        return queryset.filter(query)

    def filter_category(
        self, queryset: QuerySet[Any], name: str, value: list[int]
    ) -> QuerySet[Any]:
        return self.filter_category_subtrees(
            queryset, Category.objects.filter(pk__in=value)
        )

    @staticmethod
    def filter_category_subtrees(
        queryset: QuerySet[Any], categories: QuerySet[Category]
    ) -> QuerySet[Any]:
        # Match each selected node and its descendants using MPTT bounds.
        # Combining the subtrees with OR avoids duplicate products when a
        # customer selects both a parent and one of its children.
        query = Q()
        for tree_id, left, right in categories.values_list("tree_id", "lft", "rght"):
            query |= Q(
                category__tree_id=tree_id,
                category__lft__gte=left,
                category__rght__lte=right,
            )
        return queryset.filter(query) if query else queryset.none()

    def filter_in_stock(
        self, queryset: QuerySet[Any], name: str, value: bool
    ) -> QuerySet[Any]:
        if value:
            return queryset.filter(stock_quantity__gt=F("reserved_quantity"))
        return queryset.filter(stock_quantity=F("reserved_quantity"))

    def filter_on_sale(
        self, queryset: QuerySet[Any], name: str, value: bool
    ) -> QuerySet[Any]:
        if value:
            return queryset.filter(compare_at_price__isnull=False)
        return queryset.filter(compare_at_price__isnull=True)

    def filter_sort(
        self, queryset: QuerySet[Any], name: str, value: str
    ) -> QuerySet[Any]:
        if value == "featured":
            return queryset.order_by("-is_featured", "title", "id")
        ordering = {
            "title": "title",
            "-title": "-title",
            "price": "default_price",
            "-price": "-default_price",
            "newest": "-created_at",
        }[value]
        return queryset.order_by(ordering, "id")

    def filter_category_title(
        self, queryset: QuerySet[Any], name: str, value: list[str]
    ) -> QuerySet[Any]:
        categories = filter_translated_field(
            Category.objects.all(),
            field_path="title",
            lookup_expr="in",
            value=value,
        )
        return self.filter_category_subtrees(queryset, categories)

    def filter_store_title(
        self, queryset: QuerySet[Any], name: str, value: Any
    ) -> QuerySet[Any]:
        return filter_translated_field(
            queryset,
            field_path="store__title",
            lookup_expr="icontains",
            value=value,
        )

    def filter_brand_title(
        self, queryset: QuerySet[Any], name: str, value: list[str]
    ) -> QuerySet[Any]:
        query = Q()
        for title in value:
            for field in get_localized_field_names("brand__title"):
                query |= Q(**{f"{field}__icontains": title})
        return queryset.filter(query)

    class Meta:
        model = Product
        fields = {
            "is_newest": ["exact"],
            "is_best_seller": ["exact"],
            "is_featured": ["exact"],
        }
