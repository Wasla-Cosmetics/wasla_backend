from typing import Any, cast

from django.conf import settings
from django.db.models import Avg
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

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
from apps.catalog.search import CATALOG_SEARCH_TYPES
from apps.core.serializers import AllLanguagesModelSerializer
from apps.orders.models import Order, OrderItem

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
                _("Choose only from product, category, brand, store, and ad.")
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
            "placement",
            "position",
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


class StoreSerializer(AllLanguagesModelSerializer):
    class Meta:
        model = Store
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


class CategorySerializer(AllLanguagesModelSerializer):
    class Meta:
        model = Category
        fields = [
            "id",
            "title",
            "image",
            "parent",
            *PUBLICATION_FIELDS,
        ]

    def validate(self, attrs: Any) -> dict[str, Any]:
        validate_publication_window(attrs, self.instance)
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

        return attrs


class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ["id", "image"]


class ProductVariantSerializer(serializers.ModelSerializer):
    discount_percentage = serializers.IntegerField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "title",
            "variant_label",
            "image",
            "default_price",
            "compare_at_price",
            "discount_percentage",
            "available_quantity",
        ]


class ProductSerializer(AllLanguagesModelSerializer):
    images = ProductImageSerializer(many=True, read_only=True)
    discount_percentage = serializers.IntegerField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(default=settings.DEFAULT_CURRENCY, read_only=True)
    variant_parent: serializers.PrimaryKeyRelatedField = (
        serializers.PrimaryKeyRelatedField(read_only=True)
    )
    variants = serializers.SerializerMethodField()
    average_rating = serializers.SerializerMethodField()
    reviews_count = serializers.SerializerMethodField()
    store_id = serializers.PrimaryKeyRelatedField(
        queryset=Store.objects.all(),
        source="store",
    )
    category_id = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        source="category",
    )
    brand_id = serializers.PrimaryKeyRelatedField(
        queryset=Brand.objects.all(),
        source="brand",
    )
    variant_parent_id = serializers.PrimaryKeyRelatedField(
        source="variant_parent",
        queryset=Product.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Product
        extra_kwargs: dict[str, dict[str, object]] = {"sku": {"validators": []}}
        fields = [
            "id",
            "store_id",
            "category_id",
            "brand_id",
            "variant_label",
            "variant_parent_id",
            "variant_parent",
            "variants",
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
            "currency",
            "stock_quantity",
            "available_quantity",
            "is_newest",
            "is_best_seller",
            "is_featured",
            "average_rating",
            "reviews_count",
        ]

    def get_variants(self, obj: Product) -> list[dict[str, Any]]:
        prefetched = getattr(obj, "_prefetched_objects_cache", {})
        if obj.variant_parent_id:
            if "variant_parent" not in obj._state.fields_cache:
                return []
            parent = obj.variant_parent
            if parent is None:
                return []
            parent_prefetched = getattr(parent, "_prefetched_objects_cache", {})
            if "variants" not in parent_prefetched:
                return []
            family = [parent, *parent.variants.all()]
        else:
            if "variants" not in prefetched:
                return []
            family = [obj, *obj.variants.all()]

        if len(family) <= 1:
            return []
        user = getattr(self.context.get("request"), "user", None)
        if not (
            user is not None
            and getattr(user, "is_staff", False)
            and user.has_perm("catalog.view_product")
        ):
            family = [product for product in family if product.is_available_for_sale()]
        if len(family) <= 1:
            return []
        return cast(
            list[dict[str, Any]],
            ProductVariantSerializer(family, many=True, context=self.context).data,
        )

    def get_average_rating(self, obj: Product) -> float | None:
        if hasattr(obj, "average_rating"):
            value = obj.average_rating
        else:
            value = obj.reviews.aggregate(value=Avg("rating"))["value"]
        if value is None:
            return None
        return round(float(value), 2)

    def get_reviews_count(self, obj: Product) -> int:
        if hasattr(obj, "reviews_count"):
            return int(obj.reviews_count)
        return obj.reviews.count()

    def validate(self, attrs: Any) -> dict[str, Any]:
        validate_publication_window(attrs, self.instance)
        category = attrs.get("category")
        if (
            category
            and (self.instance is None or category.pk != self.instance.category_id)
            and category.subcategories.exists()
        ):
            raise serializers.ValidationError(
                {
                    "category_id": _("Choose a subcategory of %(category)s.")
                    % {"category": category.title}
                }
            )
        variant_parent = attrs.get(
            "variant_parent",
            self.instance.variant_parent if self.instance else None,
        )
        if variant_parent is not None:
            if self.instance and variant_parent.pk == self.instance.pk:
                raise serializers.ValidationError(
                    {"variant_parent_id": _("Variant parent cannot be itself.")}
                )
            if variant_parent.variant_parent_id or (
                self.instance and self.instance.variants.exists()
            ):
                raise serializers.ValidationError(
                    {
                        "variant_parent_id": _(
                            "Variant parent must be a top-level product."
                        )
                    }
                )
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

        if "sku" in attrs:
            sku_value = attrs["sku"]
            normalized_sku = (
                sku_value.strip().upper() if isinstance(sku_value, str) else sku_value
            )
            attrs["sku"] = normalized_sku or None
            if attrs["sku"]:
                matches = Product.objects.filter(sku__iexact=attrs["sku"])
                if self.instance:
                    matches = matches.exclude(pk=self.instance.pk)
                if matches.exists():
                    raise serializers.ValidationError(
                        {"sku": _("A product with this SKU already exists.")}
                    )
        if "barcode" in attrs:
            barcode_value = attrs["barcode"]
            normalized_barcode = (
                barcode_value.strip()
                if isinstance(barcode_value, str)
                else barcode_value
            )
            attrs["barcode"] = normalized_barcode or None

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
    user_id = serializers.IntegerField(read_only=True)
    user_full_name = serializers.CharField(source="user.full_name", read_only=True)
    user_image = serializers.ImageField(source="user.image", read_only=True)
    reviewer_name = serializers.CharField(source="user.full_name", read_only=True)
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
            "user_id",
            "user_full_name",
            "user_image",
            "reviewer_name",
            "rating",
            "description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "product",
            "user_id",
            "user_full_name",
            "user_image",
            "reviewer_name",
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
            product = self.instance.product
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

        if self.instance is None and (
            not getattr(user, "is_authenticated", False)
            or not OrderItem.objects.filter(
                product=product,
                order__user=user,
                order__status=Order.Status.DELIVERED,
            ).exists()
        ):
            raise serializers.ValidationError(
                {"product_id": _("You can only review a product after receiving it.")}
            )

        return attrs


class WishlistItemSerializer(serializers.ModelSerializer):
    product_id = serializers.PrimaryKeyRelatedField(
        source="product",
        queryset=Product.objects.all(),
    )

    class Meta:
        model = WishlistItem
        fields = ["id", "product_id", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_product_id(self, product: Product) -> Product:
        if not product.is_available_for_sale():
            raise serializers.ValidationError(_("Product is not available."))
        return product


class CatalogSearchResultSerializer(serializers.Serializer):
    serializer_classes = {
        "product": ProductSerializer,
        "category": CategorySerializer,
        "brand": BrandSerializer,
        "store": StoreSerializer,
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
