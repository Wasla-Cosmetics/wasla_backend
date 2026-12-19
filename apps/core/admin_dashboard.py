from datetime import datetime
from typing import Any

from django.db.models import Count, F, Q, QuerySet, Sum
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import User
from apps.catalog.models import (
    Ad,
    Brand,
    Category,
    Product,
    ProductReview,
    Store,
    category_ids_with_published_store,
)

LOW_STOCK_THRESHOLD = 5
PUBLISHING_QUEUE_SIZE = 8

PUBLICATION_STATUSES = {
    "live": (_("Live"), "success"),
    "hidden": (_("Hidden by catalog"), "warning"),
    "scheduled": (_("Scheduled"), "info"),
    "expired": (_("Expired"), "muted"),
    "draft": (_("Draft"), "muted"),
}


def storefront_visible_products_q(at: datetime | None = None) -> Q:
    """Products customers can actually see: the product, its category, and its
    brand must be currently published, and the category must belong to at
    least one currently published store."""
    return (
        Product.currently_published_q(at=at)
        & Category.currently_published_q("category", at=at)
        & Brand.currently_published_q("brand", at=at)
        & Q(category_id__in=category_ids_with_published_store(at=at))
    )


def missing_sku_q() -> Q:
    return Q(sku__isnull=True) | Q(sku="")


def publication_status(product: Product, at: datetime) -> str:
    if not product.is_published:
        return "draft"
    if product.published_at is not None and product.published_at > at:
        return "scheduled"
    if product.unpublished_at is not None and product.unpublished_at <= at:
        return "expired"
    if not (
        product.category.is_published_at(at)
        and any(store.is_published_at(at) for store in product.category.stores.all())
        and product.brand.is_published_at(at)
    ):
        return "hidden"
    return "live"


def with_publication_status(products: QuerySet[Product], at: datetime) -> list[Product]:
    annotated = list(products)
    for product in annotated:
        status = publication_status(product, at)
        label, tone = PUBLICATION_STATUSES[status]
        product.publication_status = status  # type: ignore[attr-defined]
        product.publication_label = label  # type: ignore[attr-defined]
        product.publication_tone = tone  # type: ignore[attr-defined]
    return annotated


def dashboard_callback(
    request: HttpRequest | None, context: dict[str, Any]
) -> dict[str, Any]:
    now = timezone.now()
    product_changelist = reverse("admin:catalog_product_changelist")

    def has_permission(permission: str) -> bool:
        return request is None or request.user.has_perm(permission)

    def can_view(app_label: str, model_name: str) -> bool:
        return has_permission(f"{app_label}.view_{model_name}") or has_permission(
            f"{app_label}.change_{model_name}"
        )

    can_view_products = can_view("catalog", "product")
    can_view_reviews = can_view("catalog", "productreview")

    product_metrics = Product.objects.aggregate(
        total_products=Count("id"),
        total_units=Sum("stock_quantity"),
        live_products=Count("id", filter=storefront_visible_products_q(now)),
        published_products=Count("id", filter=Product.currently_published_q(at=now)),
        draft_products=Count("id", filter=Q(is_published=False)),
        scheduled_products=Count(
            "id",
            filter=Q(is_published=True, published_at__gt=now),
        ),
        missing_sku=Count("id", filter=missing_sku_q()),
        low_stock_products=Count(
            "id",
            filter=Q(
                stock_quantity__gt=F("reserved_quantity"),
                stock_quantity__lte=F("reserved_quantity") + LOW_STOCK_THRESHOLD,
            ),
        ),
        out_of_stock_products=Count(
            "id",
            filter=Q(stock_quantity=F("reserved_quantity")),
        ),
        best_sellers=Count(
            "id",
            filter=Q(is_best_seller=True),
        ),
    )

    customer_metrics = User.objects.aggregate(
        total_customers=Count(
            "id",
            filter=Q(is_staff=False),
        ),
        active_customers=Count(
            "id",
            filter=Q(is_staff=False, is_active=True),
        ),
    )

    products_missing_arabic = Product.objects.filter(
        Q(title_ar__isnull=True)
        | Q(title_ar="")
        | Q(description_ar__isnull=True)
        | Q(description_ar="")
    ).count()

    live_products = product_metrics["live_products"] or 0
    # Published on their own but blocked by an unpublished category/store/brand.
    hidden_products = (product_metrics["published_products"] or 0) - live_products

    seller_stats = [
        {
            "title": _("Products"),
            "value": product_metrics["total_products"] or 0,
            "description": _("Products in the catalog"),
            "icon": "inventory_2",
            "tone": "teal",
            "url": product_changelist,
            "visible": can_view_products,
        },
        {
            "title": _("Live Products"),
            "value": live_products,
            "description": _("Visible to customers right now"),
            "icon": "storefront",
            "tone": "navy",
            "url": product_changelist + "?is_published__exact=1",
            "visible": can_view_products,
        },
        {
            "title": _("Low Stock"),
            "value": product_metrics["low_stock_products"] or 0,
            "description": _("Products with 1–5 available units"),
            "icon": "warning",
            "tone": "warning",
            "url": product_changelist,
            "visible": can_view_products,
        },
        {
            "title": _("Customers"),
            "value": customer_metrics["total_customers"] or 0,
            "description": _("Registered customer accounts"),
            "icon": "group",
            "tone": "blue",
            "url": reverse("admin:accounts_user_changelist"),
            "visible": can_view("accounts", "user"),
        },
    ]
    seller_stats = [stat for stat in seller_stats if stat["visible"]]

    catalog_health = [
        {
            "label": _("Brands"),
            "value": Brand.objects.count(),
            "url": reverse("admin:catalog_brand_changelist"),
            "visible": can_view("catalog", "brand"),
        },
        {
            "label": _("Stores"),
            "value": Store.objects.count(),
            "url": reverse("admin:catalog_store_changelist"),
            "visible": can_view("catalog", "store"),
        },
        {
            "label": _("Categories"),
            "value": Category.objects.count(),
            "url": reverse("admin:catalog_category_changelist"),
            "visible": can_view("catalog", "category"),
        },
        {
            "label": _("Live ads"),
            "value": Ad.objects.filter(Ad.currently_published_q(at=now)).count(),
            "url": reverse("admin:catalog_ad_changelist") + "?is_published__exact=1",
            "visible": can_view("catalog", "ad"),
        },
        {
            "label": _("Inventory units"),
            "value": product_metrics["total_units"] or 0,
            "url": product_changelist,
            "visible": can_view_products,
        },
        {
            "label": _("Out of stock"),
            "value": product_metrics["out_of_stock_products"] or 0,
            "url": product_changelist,
            "alert": True,
            "visible": can_view_products,
        },
        {
            "label": _("Best sellers"),
            "value": product_metrics["best_sellers"] or 0,
            "url": product_changelist + "?is_best_seller__exact=1",
            "visible": can_view_products,
        },
        {
            "label": _("Draft products"),
            "value": product_metrics["draft_products"] or 0,
            "url": product_changelist + "?is_published__exact=0",
            "visible": can_view_products,
        },
        {
            "label": _("Scheduled products"),
            "value": product_metrics["scheduled_products"] or 0,
            "url": product_changelist
            + "?"
            + urlencode(
                {"is_published__exact": "1", "published_at__gt": now.isoformat()}
            ),
            "visible": can_view_products,
        },
        {
            "label": _("Hidden by catalog"),
            "value": hidden_products,
            "url": None,
            "alert": True,
            "visible": can_view_products,
        },
        {
            "label": _("Missing SKU"),
            "value": product_metrics["missing_sku"] or 0,
            "url": product_changelist + "?sku__isnull=True",
            "alert": True,
            "visible": can_view_products,
        },
        {
            "label": _("Missing Arabic content"),
            "value": products_missing_arabic,
            "url": None,
            "alert": True,
            "visible": can_view_products,
        },
        {
            "label": _("Product reviews"),
            "value": ProductReview.objects.count(),
            "url": reverse("admin:catalog_productreview_changelist"),
            "visible": can_view_reviews,
        },
    ]
    catalog_health = [item for item in catalog_health if item["visible"]]

    product_queryset = Product.objects.select_related(
        "category", "brand"
    ).prefetch_related("category__stores")

    low_stock_products = (
        with_publication_status(
            product_queryset.annotate(
                available_stock=F("stock_quantity") - F("reserved_quantity")
            )
            .filter(available_stock__lte=LOW_STOCK_THRESHOLD)
            .order_by("available_stock", "title")[:8],
            now,
        )
        if can_view_products
        else []
    )

    recent_products = (
        with_publication_status(
            product_queryset.order_by("-created_at")[:6],
            now,
        )
        if can_view_products
        else []
    )

    # Products that are not live yet: drafts, scheduled, expired, or blocked
    # by an unpublished parent. Recently touched ones first.
    publishing_queue = (
        with_publication_status(
            product_queryset.exclude(storefront_visible_products_q(now)).order_by(
                "-updated_at"
            )[:PUBLISHING_QUEUE_SIZE],
            now,
        )
        if can_view_products
        else []
    )

    recent_reviews = (
        ProductReview.objects.select_related("product", "user").order_by("-created_at")[
            :6
        ]
        if can_view_reviews
        else []
    )

    context.update(
        {
            "title": _("Marketplace Dashboard"),
            "seller_stats": seller_stats,
            "catalog_health": catalog_health,
            "low_stock_products": low_stock_products,
            "recent_products": recent_products,
            "publishing_queue": publishing_queue,
            "recent_reviews": recent_reviews,
            "low_stock_threshold": LOW_STOCK_THRESHOLD,
            "can_view_products": can_view_products,
            "can_view_reviews": can_view_reviews,
            "can_add_ad": has_permission("catalog.add_ad"),
            "can_add_category": has_permission("catalog.add_category"),
            "can_add_product": has_permission("catalog.add_product"),
        }
    )

    return context
