from typing import Any

from django.conf import settings
from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy as _
from modeltranslation.admin import TabbedTranslationAdmin
from unfold.admin import ModelAdmin, TabularInline

from apps.catalog.forms import ProductAdminForm
from apps.catalog.models import (
    Ad,
    Brand,
    Category,
    Product,
    ProductImage,
    ProductReview,
    Store,
    WishlistItem,
)
from apps.core.translation import get_localized_field_names


class ProductImageInline(TabularInline):
    model = ProductImage
    extra = 1
    tab = False
    show_count = True
    fields = ("image",)

    verbose_name = _("Additional product image")
    verbose_name_plural = _("Additional product images")


@admin.register(Brand)
class BrandAdmin(ModelAdmin, TabbedTranslationAdmin):
    list_display = ("title", "is_published", "created_at", "updated_at")
    list_filter = ("is_published",)
    search_fields = get_localized_field_names("title")
    ordering = ("title",)
    list_per_page = 25


@admin.register(Store)
class StoreAdmin(ModelAdmin, TabbedTranslationAdmin):
    list_display = ("title", "is_published", "created_at", "updated_at")
    list_filter = ("is_published",)
    search_fields = get_localized_field_names("title")
    ordering = ("title",)
    list_per_page = 25


@admin.register(Ad)
class AdAdmin(ModelAdmin, TabbedTranslationAdmin):
    list_display = (
        "title",
        "placement",
        "position",
        "is_published",
        "published_at",
        "unpublished_at",
        "created_at",
        "updated_at",
    )
    list_filter = ("placement", "is_published")
    search_fields = get_localized_field_names("title", "subtitle")
    ordering = ("position", "id")
    list_per_page = 25


@admin.register(Category)
class CategoryAdmin(ModelAdmin, TabbedTranslationAdmin):
    list_display = (
        "category_tree",
        "parent",
        "is_published",
        "created_at",
    )
    list_display_links = ("category_tree",)
    list_filter = ("is_published",)
    search_fields = get_localized_field_names("title")
    list_per_page = 50
    list_filter_submit = True

    @admin.display(description=_("Category"), ordering="tree_id")
    def category_tree(self, obj: Category) -> str:
        indentation = "— " * obj.level
        return f"{indentation}{obj.title}"

    def get_queryset(self, request: HttpRequest) -> QuerySet[Category]:
        return (
            super()
            .get_queryset(request)
            .select_related("parent")
            .order_by("tree_id", "lft")
        )


@admin.register(Product)
class ProductAdmin(ModelAdmin):
    form = ProductAdminForm
    change_form_template = "admin/catalog/product/change_form.html"
    warn_unsaved_form = True

    inlines = (ProductImageInline,)
    list_display = (
        "product_thumbnail",
        "title",
        "sku",
        "barcode",
        "store",
        "brand",
        "category",
        "variant_label",
        "default_price",
        "compare_at_price",
        "discount_percentage",
        "stock_quantity",
        "is_published",
        "is_featured",
        "is_newest",
        "is_best_seller",
    )
    list_filter = (
        "store",
        "brand",
        "category",
        "is_published",
        "is_featured",
        "is_newest",
        "is_best_seller",
        "created_at",
    )
    search_fields = (
        *get_localized_field_names("title", "description"),
        *get_localized_field_names("store__title"),
        *get_localized_field_names("brand__title"),
        *get_localized_field_names("category__title"),
        "sku",
        "barcode",
    )
    readonly_fields = (
        "discount_percentage",
        "created_at",
        "updated_at",
    )
    list_select_related = (
        "store",
        "brand",
        "category",
    )
    list_per_page = 25
    list_filter_submit = True
    list_fullwidth = True

    def get_object(
        self, request: HttpRequest, object_id: str, from_field: str | None = None
    ) -> Product | None:
        product = super().get_object(request, object_id, from_field)
        if product is not None and request.method == "POST":
            return Product.objects.select_for_update().filter(pk=product.pk).first()
        return product

    def render_change_form(
        self,
        request: HttpRequest,
        context: dict[str, Any],
        add: bool = False,
        change: bool = False,
        form_url: str = "",
        obj: Product | None = None,
    ) -> Any:
        context["wasla_currency"] = settings.DEFAULT_CURRENCY
        return super().render_change_form(request, context, add, change, form_url, obj)

    @admin.display(description=_("Image"))
    def product_thumbnail(self, obj: Product) -> str | SafeString:
        if not obj.image:
            return "—"

        return format_html(
            '<img src="{}" alt="{}" '
            'style="width:42px;height:42px;object-fit:cover;'
            'border-radius:8px;" />',
            obj.image.url,
            obj.title,
        )


@admin.register(ProductReview)
class ProductReviewAdmin(ModelAdmin):
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    list_display = (
        "product",
        "user",
        "rating",
        "created_at",
        "updated_at",
    )
    list_filter = (
        "rating",
        "created_at",
    )
    search_fields = (
        *get_localized_field_names("product__title"),
        "user__phone",
        "user__full_name",
        "description",
    )
    readonly_fields = (
        "product",
        "user",
        "created_at",
        "updated_at",
    )
    list_select_related = (
        "product",
        "user",
    )
    ordering = ("-created_at",)
    list_per_page = 25
    list_filter_submit = True


@admin.register(WishlistItem)
class WishlistItemAdmin(ModelAdmin):
    list_display = ("user", "product", "created_at")
    search_fields = (
        "user__phone",
        "user__email",
        *get_localized_field_names("product__title"),
    )
    readonly_fields = ("created_at", "updated_at")
    list_select_related = ("user", "product")
    ordering = ("-created_at",)
    list_per_page = 25
