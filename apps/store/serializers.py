from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.serializers import AllLanguagesModelSerializer
from apps.store.models import (
    Ad,
    Branch,
    Brand,
    Category,
    Product,
    ProductImage,
    ProductReview,
)
from apps.store.search import CATALOG_SEARCH_TYPES

PUBLICATION_FIELDS = ["is_published", "published_at", "unpublished_at"]


def validate_publication_window(
    attrs: dict[str, Any], instance: Any = None
) -> dict[str, Any]:
    published_at = attrs.get(
        "published_at", instance.published_at if instance else None
    )
    unpublished_at = attrs.get(
        "unpublished_at", instance.unpublished_at if instance else None
    )
    if published_at and unpublished_at and unpublished_at <= published_at:
        raise serializers.ValidationError(
            {"unpublished_at": _("Unpublished time must be after published time.")}
        )
    return attrs


class CatalogSearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=100, trim_whitespace=True)
    types = serializers.CharField(required=False, allow_blank=False)

    def validate_types(self, value: str) -> tuple[str, ...]:
        result_types = tuple(
            dict.fromkeys(item.strip().lower() for item in value.split(","))
        )
        if not result_types or any(
            result_type not in CATALOG_SEARCH_TYPES for result_type in result_types
        ):
            raise serializers.ValidationError(
                _("Choose only from product, category, brand, branch, and ad.")
            )
        return result_types

    def validate(self, attrs: Any) -> dict[str, Any]:
        attrs.setdefault("types", CATALOG_SEARCH_TYPES)
        return attrs


class AdSerializer(AllLanguagesModelSerializer):
    class Meta:
        model = Ad
        fields = [
            "id",
            "title",
            "subtitle",
            "image",
            "destination_url",
            *PUBLICATION_FIELDS,
        ]

    def validate(self, attrs: Any) -> dict[str, Any]:
        return validate_publication_window(attrs, self.instance)


class BrandSerializer(AllLanguagesModelSerializer):
    class Meta:
        model = Brand
        fields = [
            "id",
            "title",
            "image",
            *PUBLICATION_FIELDS,
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs: Any) -> dict[str, Any]:
        return validate_publication_window(attrs, self.instance)


class BranchSerializer(AllLanguagesModelSerializer):
    brand = BrandSerializer(read_only=True)
    brand_id = serializers.PrimaryKeyRelatedField(
        queryset=Brand.objects.all(),
        source="brand",
        write_only=True,
    )

    class Meta:
        model = Branch
        fields = [
            "id",
            "brand_id",
            "brand",
            "title",
            "image",
            *PUBLICATION_FIELDS,
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs: Any) -> dict[str, Any]:
        return validate_publication_window(attrs, self.instance)


class CategorySerializer(AllLanguagesModelSerializer):
    branch = BranchSerializer(read_only=True)
    branch_id = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(),
        source="branch",
        write_only=True,
    )

    class Meta:
        model = Category
        fields = [
            "id",
            "branch_id",
            "branch",
            "title",
            "image",
            "parent",
            *PUBLICATION_FIELDS,
        ]

    def validate(self, attrs: Any) -> dict[str, Any]:
        validate_publication_window(attrs, self.instance)
        branch = attrs.get(
            "branch",
            self.instance.branch if self.instance else None,
        )
        parent = attrs.get(
            "parent",
            self.instance.parent if self.instance else None,
        )

        if (
            self.instance
            and parent
            and (
                parent.pk == self.instance.pk or parent.is_descendant_of(self.instance)
            )
        ):
            raise serializers.ValidationError(
                {"parent": _("Category parent cannot be itself or a descendant.")}
            )

        if parent and branch and parent.branch_id != branch.id:
            raise serializers.ValidationError(
                {"parent": _("Category and parent must belong to the same branch.")}
            )

        if (
            self.instance
            and branch
            and self.instance.subcategories.exclude(branch=branch).exists()
        ):
            raise serializers.ValidationError(
                {
                    "branch_id": _(
                        "Category and children must belong to the same branch."
                    )
                }
            )

        return attrs


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image"]


class ProductSerializer(AllLanguagesModelSerializer):
    category = CategorySerializer(read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)
    discount_percentage = serializers.IntegerField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
        write_only=True,
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "category_id",
            "category",
            "title",
            "description",
            "sku",
            "barcode",
            *PUBLICATION_FIELDS,
            "image",
            "images",
            "default_price",
            "compare_at_price",
            "discount_percentage",
            "stock_quantity",
            "available_quantity",
            "is_newest",
            "is_best_seller",
        ]

    def validate(self, attrs: Any) -> dict[str, Any]:
        validate_publication_window(attrs, self.instance)
        default_price = attrs.get(
            "default_price",
            self.instance.default_price if self.instance else 0,
        )
        compare_at_price = attrs.get(
            "compare_at_price",
            self.instance.compare_at_price if self.instance else None,
        )
        stock_quantity = attrs.get(
            "stock_quantity",
            self.instance.stock_quantity if self.instance else 0,
        )
        reserved_quantity = self.instance.reserved_quantity if self.instance else 0

        if compare_at_price is not None and compare_at_price <= default_price:
            raise serializers.ValidationError(
                {
                    "compare_at_price": _(
                        "Compare-at price must be greater than the default price."
                    )
                }
            )

        if stock_quantity < reserved_quantity:
            raise serializers.ValidationError(
                {
                    "stock_quantity": _(
                        "Stock quantity cannot be lower than reserved quantity."
                    )
                }
            )

        if "sku" in attrs and attrs["sku"]:
            attrs["sku"] = attrs["sku"].strip().upper()
        if "barcode" in attrs and attrs["barcode"]:
            attrs["barcode"] = attrs["barcode"].strip()

        is_published = attrs.get(
            "is_published", self.instance.is_published if self.instance else False
        )
        sku = attrs.get("sku", self.instance.sku if self.instance else None)
        if is_published and not sku:
            raise serializers.ValidationError(
                {"sku": _("A SKU is required before publishing.")}
            )
        if is_published and default_price <= 0:
            raise serializers.ValidationError(
                {"default_price": _("A positive price is required before publishing.")}
            )

        return attrs


class ProductReviewSerializer(serializers.ModelSerializer):
    product_id = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(),
        source="product",
        write_only=True,
        required=False,
    )

    class Meta:
        model = ProductReview
        fields = [
            "id",
            "product_id",
            "product",
            "rating",
            "description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "product",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs: Any) -> dict[str, Any]:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        product = attrs.get("product")

        if self.instance:
            if product and product.pk != self.instance.product_id:
                raise serializers.ValidationError(
                    {"product_id": _("Product cannot be changed.")}
                )
            attrs.pop("product", None)
        elif product is None:
            raise serializers.ValidationError(
                {"product_id": _("This field is required.")}
            )

        if product and not product.is_available_for_sale():
            raise serializers.ValidationError(
                {"product_id": _("Product is not available for review.")}
            )

        if (
            request
            and request.method == "POST"
            and user
            and product
            and ProductReview.objects.filter(product=product, user=user).exists()
        ):
            raise serializers.ValidationError(
                {"product_id": _("You already reviewed this product.")}
            )

        return attrs


class CatalogSearchResultSerializer(serializers.Serializer):
    serializer_classes = {
        "product": ProductSerializer,
        "category": CategorySerializer,
        "brand": BrandSerializer,
        "branch": BranchSerializer,
        "ad": AdSerializer,
    }

    def to_representation(self, instance: Any) -> dict[str, Any]:
        result_type = instance["type"]
        serializer_class = self.serializer_classes[result_type]
        serialized = serializer_class(
            instance["object"],
            context=self.context,
        ).data
        return {"type": result_type, **serialized}
