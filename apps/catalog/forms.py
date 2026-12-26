from __future__ import annotations

from typing import Any

from django import forms
from django.utils.translation import gettext_lazy as _
from unfold.widgets import (
    UnfoldAdminDecimalFieldWidget,
    UnfoldAdminImageFieldWidget,
    UnfoldAdminIntegerFieldWidget,
    UnfoldAdminSelectWidget,
    UnfoldAdminTextareaWidget,
    UnfoldAdminTextInputWidget,
    UnfoldBooleanSwitchWidget,
)

from apps.catalog.models import Brand, Category, Product, Store


class ProductAdminForm(forms.ModelForm):
    title_en = forms.CharField(
        label=_("Product name"),
        max_length=255,
        widget=UnfoldAdminTextInputWidget(
            attrs={
                "dir": "ltr",
                "lang": "en",
                "placeholder": "Enter the product name in English",
                "autocomplete": "off",
            }
        ),
    )

    title_ar = forms.CharField(
        label=_("اسم المنتج"),
        max_length=255,
        widget=UnfoldAdminTextInputWidget(
            attrs={
                "dir": "rtl",
                "lang": "ar",
                "placeholder": "أدخل اسم المنتج باللغة العربية",
                "autocomplete": "off",
            }
        ),
    )

    description_en = forms.CharField(
        label=_("Full description"),
        max_length=2000,
        widget=UnfoldAdminTextareaWidget(
            attrs={
                "dir": "ltr",
                "lang": "en",
                "rows": 8,
                "placeholder": (
                    "Describe the product, its benefits, " "features, and usage."
                ),
            }
        ),
    )

    description_ar = forms.CharField(
        label=_("الوصف الكامل"),
        max_length=2000,
        widget=UnfoldAdminTextareaWidget(
            attrs={
                "dir": "rtl",
                "lang": "ar",
                "rows": 8,
                "placeholder": ("اكتب وصف المنتج ومميزاته وفوائده " "وطريقة استخدامه"),
            }
        ),
    )

    store: forms.ModelChoiceField[Store] = forms.ModelChoiceField(
        label=_("Store"),
        queryset=Store.objects.all(),
        empty_label=_("Select a store"),
        widget=UnfoldAdminSelectWidget(),
    )

    category: forms.ModelChoiceField[Category] = forms.ModelChoiceField(
        label=_("Category"),
        queryset=Category.objects.order_by("tree_id", "lft"),
        empty_label=_("Select a category"),
        widget=UnfoldAdminSelectWidget(),
    )

    brand: forms.ModelChoiceField[Brand] = forms.ModelChoiceField(
        label=_("Brand"),
        queryset=Brand.objects.all(),
        empty_label=_("Select a brand"),
        widget=UnfoldAdminSelectWidget(),
    )

    image = forms.ImageField(
        label=_("Primary product image"),
        required=False,
        help_text=_("Use a square JPG, PNG, or WebP image " "for the best result."),
        widget=UnfoldAdminImageFieldWidget(),
    )

    sku = forms.CharField(
        label=_("SKU"),
        max_length=64,
        required=False,
        empty_value=None,
        widget=UnfoldAdminTextInputWidget(),
    )

    barcode = forms.CharField(
        label=_("Barcode"),
        max_length=64,
        required=False,
        empty_value=None,
        widget=UnfoldAdminTextInputWidget(),
    )

    default_price = forms.DecimalField(
        label=_("Selling price"),
        min_value=0,
        max_digits=10,
        decimal_places=2,
        widget=UnfoldAdminDecimalFieldWidget(
            attrs={
                "min": "0",
                "step": "0.01",
                "inputmode": "decimal",
            }
        ),
    )

    compare_at_price = forms.DecimalField(
        label=_("Compare-at price"),
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        help_text=_("Optional. It must be greater than the selling price."),
        widget=UnfoldAdminDecimalFieldWidget(
            attrs={
                "min": "0",
                "step": "0.01",
                "inputmode": "decimal",
            }
        ),
    )

    stock_quantity = forms.IntegerField(
        label=_("Stock"),
        min_value=0,
        widget=UnfoldAdminIntegerFieldWidget(
            attrs={
                "min": "0",
                "step": "1",
                "inputmode": "numeric",
            }
        ),
    )

    is_published = forms.BooleanField(
        label=_("Published"),
        required=False,
        widget=UnfoldBooleanSwitchWidget(),
    )

    is_newest = forms.BooleanField(
        label=_("Show as new"),
        required=False,
        widget=UnfoldBooleanSwitchWidget(),
    )

    is_best_seller = forms.BooleanField(
        label=_("Show as best seller"),
        required=False,
        widget=UnfoldBooleanSwitchWidget(),
    )

    is_featured = forms.BooleanField(
        label=_("Show as featured"),
        required=False,
        widget=UnfoldBooleanSwitchWidget(),
    )

    variant_label = forms.CharField(
        label=_("Variant label"),
        max_length=120,
        required=False,
        help_text=_("Optional size, shade, or option shown beside the product."),
        widget=UnfoldAdminTextInputWidget(),
    )

    variant_parent = forms.ModelChoiceField(
        label=_("Variant parent"),
        queryset=Product.objects.all(),
        required=False,
        empty_label=_("Standalone product"),
        widget=UnfoldAdminSelectWidget(),
    )

    class Meta:
        model = Product

        fields = (
            "title_en",
            "title_ar",
            "description_en",
            "description_ar",
            "store",
            "category",
            "brand",
            "variant_parent",
            "variant_label",
            "image",
            "sku",
            "barcode",
            "default_price",
            "compare_at_price",
            "stock_quantity",
            "is_published",
            "published_at",
            "unpublished_at",
            "is_newest",
            "is_best_seller",
            "is_featured",
        )

    def category_tree(self) -> list[dict[str, Any]]:
        """Categories in tree order for the cascading category picker."""
        categories = self.fields["category"].queryset  # type: ignore[attr-defined]
        return [
            {"id": category.pk, "parent": category.parent_id, "title": category.title}
            for category in categories
        ]

    def clean_category(self) -> Category:
        category: Category = self.cleaned_data["category"]
        if category.pk != self.instance.category_id and category.subcategories.exists():
            raise forms.ValidationError(
                _("Choose a subcategory of %(category)s."),
                params={"category": category.title},
            )
        return category

    def clean(self) -> dict[str, Any]:
        cleaned_data = super().clean() or {}

        default_price = cleaned_data.get("default_price")
        compare_at_price = cleaned_data.get("compare_at_price")
        stock_quantity = cleaned_data.get("stock_quantity")

        if (
            default_price is not None
            and compare_at_price is not None
            and compare_at_price <= default_price
        ):
            self.add_error(
                "compare_at_price",
                _("Compare-at price must be greater " "than the selling price."),
            )

        if (
            self.instance.pk
            and stock_quantity is not None
            and stock_quantity < self.instance.reserved_quantity
        ):
            self.add_error(
                "stock_quantity",
                _("Stock quantity cannot be lower than reserved quantity."),
            )

        return cleaned_data
