from datetime import datetime
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from mptt.models import MPTTModel, TreeForeignKey

from apps.core.models import PublishableModel, TimeStampedModel


class Brand(PublishableModel, TimeStampedModel):  # type: ignore[django-manager-missing]
    objects: ClassVar[models.Manager["Brand"]]
    products: models.Manager["Product"]

    title = models.CharField(_("title"), max_length=255)
    image = models.ImageField(
        _("image"),
        upload_to="brands/",
        default="default.jpeg",
        blank=True,
    )

    class Meta:
        verbose_name = _("brand")
        verbose_name_plural = _("brands")
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title


class Store(PublishableModel, TimeStampedModel):
    objects: ClassVar[models.Manager["Store"]]
    categories: models.Manager["Category"]

    title = models.CharField(_("title"), max_length=255)
    image = models.ImageField(
        _("image"),
        upload_to="stores/",
        default="default.jpeg",
        blank=True,
    )

    class Meta:
        verbose_name = _("store")
        verbose_name_plural = _("stores")
        ordering = ["title"]

    def __str__(self) -> str:
        return self.title


class Ad(PublishableModel, TimeStampedModel):
    class Placement(models.TextChoices):
        HOME_HERO = "home_hero", _("Home hero")
        HOME_BANNER = "home_banner", _("Home banner")
        CATEGORY_BANNER = "category_banner", _("Category banner")

    objects: ClassVar[models.Manager["Ad"]]

    title = models.CharField(_("title"), max_length=200)
    subtitle = models.TextField(_("subtitle"), blank=True)
    destination_url = models.URLField(_("destination URL"), blank=True)
    image = models.ImageField(
        _("image"),
        upload_to="ads/",
        default="default.jpeg",
        blank=True,
    )
    placement = models.CharField(
        _("placement"),
        max_length=32,
        choices=Placement.choices,
        default=Placement.HOME_HERO,
        db_index=True,
    )
    position = models.PositiveIntegerField(_("position"), default=0)

    class Meta:
        verbose_name = _("ad")
        verbose_name_plural = _("ads")
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.title


class Category(  # type: ignore[django-manager-missing]
    PublishableModel, MPTTModel, TimeStampedModel
):
    objects: ClassVar[models.Manager["Category"]]
    products: models.Manager["Product"]
    subcategories: models.Manager["Category"]

    stores = models.ManyToManyField(
        Store,
        related_name="categories",
        verbose_name=_("stores"),
    )
    title = models.CharField(_("title"), max_length=255)
    image = models.ImageField(
        _("image"),
        upload_to="categories/",
        default="default.jpeg",
        blank=True,
    )
    parent = TreeForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="subcategories",
        verbose_name=_("parent"),
    )

    class MPTTMeta:
        order_insertion_by = ["title"]

    class Meta:
        verbose_name = _("category")
        verbose_name_plural = _("categories")

    def clean(self) -> None:
        super().clean()
        if (
            self.pk
            and self.parent_id
            and (self.parent_id == self.pk or self.parent.is_descendant_of(self))
        ):
            raise ValidationError(
                {"parent": _("Category parent cannot be itself or a descendant.")}
            )

    def __str__(self) -> str:
        return self.title


def category_ids_with_published_store(at: datetime | None = None) -> Any:
    return (
        Category.objects.filter(
            stores__in=Store.objects.filter(Store.currently_published_q(at=at))
        )
        .values("pk")
        .distinct()
    )


class Product(PublishableModel, TimeStampedModel):  # type: ignore[django-manager-missing]
    objects: ClassVar[models.Manager["Product"]]

    category = models.ForeignKey(
        Category,
        related_name="products",
        on_delete=models.PROTECT,
        verbose_name=_("category"),
    )
    brand = models.ForeignKey(
        Brand,
        related_name="products",
        on_delete=models.PROTECT,
        verbose_name=_("brand"),
    )
    variant_parent = models.ForeignKey(
        "self",
        related_name="variants",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("variant parent"),
    )
    variant_label = models.CharField(_("variant label"), max_length=120, blank=True)
    title = models.CharField(_("title"), max_length=255)
    image = models.ImageField(
        _("image"),
        upload_to="products/",
        default="default.jpeg",
        blank=True,
    )
    description = models.TextField(_("description"))
    sku = models.CharField(_("SKU"), max_length=64, unique=True, null=True, blank=True)
    barcode = models.CharField(
        _("barcode"), max_length=64, null=True, blank=True, db_index=True
    )
    stock_quantity = models.PositiveIntegerField(
        _("stock quantity"), default=0, validators=[MinValueValidator(0)]
    )
    reserved_quantity = models.PositiveIntegerField(
        _("reserved quantity"), default=0, validators=[MinValueValidator(0)]
    )
    default_price = models.DecimalField(
        _("default price"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        default=0,
    )
    compare_at_price = models.DecimalField(
        _("compare-at price"),
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        null=True,
        blank=True,
    )
    is_newest = models.BooleanField(_("newest"), default=False)
    is_best_seller = models.BooleanField(_("best seller"), default=False)
    is_featured = models.BooleanField(_("featured"), default=False, db_index=True)

    class Meta:
        verbose_name = _("product")
        verbose_name_plural = _("products")
        ordering = ["title"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(variant_parent=models.F("id")),
                name="product_variant_parent_not_self",
            ),
            models.CheckConstraint(
                condition=models.Q(default_price__gte=0),
                name="product_default_price_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(reserved_quantity__lte=models.F("stock_quantity")),
                name="product_reserved_quantity_within_stock",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(compare_at_price__isnull=True)
                    | models.Q(compare_at_price__gt=models.F("default_price"))
                ),
                name="compare_at_price_above_default_price",
            ),
        ]

    @property
    def discount_percentage(self) -> int:
        if self.compare_at_price is None:
            return 0

        discount = self.compare_at_price - self.default_price
        return round((discount / self.compare_at_price) * 100)

    @property
    def available_quantity(self) -> int:
        return self.stock_quantity - self.reserved_quantity

    def is_available_for_sale(self, at: datetime | None = None) -> bool:
        current_time = at or timezone.now()
        return bool(
            self.is_published_at(current_time)
            and self.category.is_published_at(current_time)
            and any(
                store.is_published_at(current_time)
                for store in self.category.stores.all()
            )
            and self.brand.is_published_at(current_time)
        )

    def __str__(self) -> str:
        return self.title

    def clean(self) -> None:
        super().clean()
        if self.sku:
            self.sku = self.sku.strip().upper()
        if self.barcode:
            self.barcode = self.barcode.strip()
        if self.variant_parent_id and self.variant_parent_id == self.pk:
            raise ValidationError(
                {"variant_parent": _("Variant parent cannot be the product itself.")}
            )
        if self.variant_parent_id:
            parent = self.variant_parent
            if parent is not None and parent.variant_parent_id:
                raise ValidationError(
                    {"variant_parent": _("Variant parent must be a top-level product.")}
                )
        if self.reserved_quantity > self.stock_quantity:
            raise ValidationError(
                {
                    "stock_quantity": _(
                        "Stock quantity cannot be lower than reserved quantity."
                    )
                }
            )
        if self.is_published and not self.sku:
            raise ValidationError({"sku": _("A SKU is required before publishing.")})
        if self.is_published and self.default_price <= 0:
            raise ValidationError(
                {"default_price": _("A positive price is required before publishing.")}
            )


class ProductImage(TimeStampedModel):
    product = models.ForeignKey(
        Product,
        related_name="images",
        on_delete=models.CASCADE,
        verbose_name=_("product"),
    )
    image = models.ImageField(_("image"), upload_to="products/")

    class Meta:
        verbose_name = _("product image")
        verbose_name_plural = _("product images")
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.product} - {self.id}"


class ProductReview(TimeStampedModel):
    product = models.ForeignKey(
        Product,
        related_name="reviews",
        on_delete=models.CASCADE,
        verbose_name=_("product"),
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="product_reviews",
        on_delete=models.CASCADE,
        verbose_name=_("user"),
    )
    rating = models.PositiveSmallIntegerField(
        _("rating"),
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    description = models.TextField(_("description"))

    class Meta:
        verbose_name = _("product review")
        verbose_name_plural = _("product reviews")
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="product_review_rating_between_1_and_5",
            ),
            models.UniqueConstraint(
                fields=["product", "user"],
                name="unique_product_review_per_user",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product} - {self.rating}"


class WishlistItem(TimeStampedModel):
    objects: ClassVar[models.Manager["WishlistItem"]]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="wishlist_items",
        on_delete=models.CASCADE,
        verbose_name=_("user"),
    )
    product = models.ForeignKey(
        Product,
        related_name="wishlist_items",
        on_delete=models.CASCADE,
        verbose_name=_("product"),
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = _("wishlist item")
        verbose_name_plural = _("wishlist items")
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_wishlist_item_per_user",
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} - {self.product}"
