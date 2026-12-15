from datetime import datetime
from typing import Any

from django.db.models import Count, Q, QuerySet, Sum
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

from apps.authentication.models import User
from apps.store.models import Ad, Branch, Brand, Category, Product, ProductReview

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
    """Products customers can actually see: the product and its whole
    category → branch → brand chain must be currently published."""
    return (
        Product.currently_published_q(at=at)
        & Category.currently_published_q("category", at=at)
        & Branch.currently_published_q("category__branch", at=at)
        & Brand.currently_published_q("category__branch__brand", at=at)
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
        and product.category.branch.is_published_at(at)
        and product.category.branch.brand.is_published_at(at)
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


def dashboard_callback(request: HttpRequest, context: dict[str, Any]) -> dict[str, Any]:
    now = timezone.now()
    product_changelist = reverse("admin:store_product_changelist")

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
                stock_quantity__gt=0,
                stock_quantity__lte=LOW_STOCK_THRESHOLD,
            ),
        ),
        out_of_stock_products=Count(
            "id",
            filter=Q(stock_quantity=0),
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
    # Published on their own but blocked by an unpublished category/branch/brand.
    hidden_products = (product_metrics["published_products"] or 0) - live_products

    seller_stats = [
        {
            "title": _("Products"),
            "value": product_metrics["total_products"] or 0,
            "description": _("Products in the catalog"),
            "icon": "inventory_2",
            "tone": "teal",
            "url": product_changelist,
        },
        {
            "title": _("Live Products"),
            "value": live_products,
            "description": _("Visible to customers right now"),
            "icon": "storefront",
            "tone": "navy",
            "url": product_changelist + "?is_published__exact=1",
        },
        {
            "title": _("Low Stock"),
            "value": product_metrics["low_stock_products"] or 0,
            "description": _("Products with 1–5 units"),
            "icon": "warning",
            "tone": "warning",
            "url": (
                product_changelist
                + "?stock_quantity__gt=0"
                + f"&stock_quantity__lte={LOW_STOCK_THRESHOLD}"
            ),
        },
        {
            "title": _("Customers"),
            "value": customer_metrics["total_customers"] or 0,
            "description": _("Registered customer accounts"),
            "icon": "group",
            "tone": "blue",
            "url": reverse("admin:authentication_user_changelist"),
        },
    ]

    catalog_health = [
        {
            "label": _("Brands"),
            "value": Brand.objects.count(),
            "url": reverse("admin:store_brand_changelist"),
        },
        {
            "label": _("Categories"),
            "value": Category.objects.count(),
            "url": reverse("admin:store_category_changelist"),
        },
        {
            "label": _("Live ads"),
            "value": Ad.objects.filter(Ad.currently_published_q(at=now)).count(),
            "url": reverse("admin:store_ad_changelist") + "?is_published__exact=1",
        },
        {
            "label": _("Inventory units"),
            "value": product_metrics["total_units"] or 0,
            "url": product_changelist,
        },
        {
            "label": _("Out of stock"),
            "value": product_metrics["out_of_stock_products"] or 0,
            "url": product_changelist + "?stock_quantity=0",
            "alert": True,
        },
        {
            "label": _("Best sellers"),
            "value": product_metrics["best_sellers"] or 0,
            "url": product_changelist + "?is_best_seller__exact=1",
        },
        {
            "label": _("Draft products"),
            "value": product_metrics["draft_products"] or 0,
            "url": product_changelist + "?is_published__exact=0",
        },
        {
            "label": _("Scheduled products"),
            "value": product_metrics["scheduled_products"] or 0,
            "url": product_changelist
            + "?"
            + urlencode(
                {"is_published__exact": "1", "published_at__gt": now.isoformat()}
            ),
        },
        {
            "label": _("Hidden by catalog"),
            "value": hidden_products,
            "url": None,
            "alert": True,
        },
        {
            "label": _("Missing SKU"),
            "value": product_metrics["missing_sku"] or 0,
            "url": product_changelist + "?sku__isnull=True",
            "alert": True,
        },
        {
            "label": _("Missing Arabic content"),
            "value": products_missing_arabic,
            "url": None,
            "alert": True,
        },
        {
            "label": _("Product reviews"),
            "value": ProductReview.objects.count(),
            "url": reverse("admin:store_productreview_changelist"),
        },
    ]

    product_chain = (
        "category",
        "category__branch",
        "category__branch__brand",
    )

    low_stock_products = with_publication_status(
        Product.objects.select_related(*product_chain)
        .filter(stock_quantity__lte=LOW_STOCK_THRESHOLD)
        .order_by("stock_quantity", "title")[:8],
        now,
    )

    recent_products = with_publication_status(
        Product.objects.select_related(*product_chain).order_by("-created_at")[:6],
        now,
    )

    # Products that are not live yet: drafts, scheduled, expired, or blocked
    # by an unpublished parent. Recently touched ones first.
    publishing_queue = with_publication_status(
        Product.objects.select_related(*product_chain)
        .exclude(storefront_visible_products_q(now))
        .order_by("-updated_at")[:PUBLISHING_QUEUE_SIZE],
        now,
    )

    recent_reviews = ProductReview.objects.select_related("product", "user").order_by(
        "-created_at"
    )[:6]

    context.update(
        {
            "title": _("Seller Dashboard"),
            "seller_stats": seller_stats,
            "catalog_health": catalog_health,
            "low_stock_products": low_stock_products,
            "recent_products": recent_products,
            "publishing_queue": publishing_queue,
            "recent_reviews": recent_reviews,
            "low_stock_threshold": LOW_STOCK_THRESHOLD,
        }
    )

    return context
