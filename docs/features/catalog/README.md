# Catalog App

The `catalog` app contains catalog and storefront models.

Catalog ownership uses three independent relations:

```text
Store → Product
Category → Product
Brand → Product
```

Each product belongs directly to one store, one category, and one brand.
Categories form a global hierarchy and are not tied to a store.

## Models

### Ad

Simple promotional ad model:

- `title`
- `subtitle`
- `image`
- `destination_url`
- `placement` (`home_hero`, `home_banner`, `category_banner`)
- `position`
- `is_published`
- `published_at`
- `unpublished_at`
- `created_at`
- `updated_at`

Public APIs return only published ads inside their configured publication window.
Ads are ordered by `position` then ID and can be filtered by exact `placement`
with `/api/ads/?placement=home_hero`.

### Brand

Customer-facing brand assigned directly to products:

- translated `title`
- `image`
- `is_published`
- `published_at`
- `unpublished_at`
- `created_at`
- `updated_at`

Deleting a brand that still has products is rejected with HTTP `409` by the
API.

### Store

Catalog storefront assigned directly to products:

- translated `title`
- `image`
- `is_published`
- `published_at`
- `unpublished_at`
- `created_at`
- `updated_at`

Deleting a store that still has products is rejected with HTTP `409` by the
API.

### Category

Tree-based product category using `django-mptt`:

- `title`
- `image`
- `parent`
- `is_published`
- `published_at`
- `unpublished_at`
- `created_at`
- `updated_at`

Categories are ordered inside the tree by `title` and form a single global
hierarchy independent of stores.

A category cannot be moved below itself or one of its descendants. Deleting a
category that still has child categories or products is rejected with HTTP
`409`, preventing accidental catalog cascades.

### Product

Catalog product model:

- `store`
- `category`
- `brand`
- `title`
- `image` as the primary product image
- `description`
- `sku` as the unique internal identifier
- `barcode` as an optional, non-unique lookup value
- `is_published` controlling public visibility
- `published_at`
- `unpublished_at`
- `stock_quantity`
- `default_price` as the current selling price
- `compare_at_price` as an optional higher reference price
- `discount_percentage` calculated from the two prices
- `currency` (`EGP`)
- `is_newest`
- `is_best_seller`
- `is_featured`
- `variant_parent` and `variant_label` for variant grouping
- `average_rating` and `reviews_count` read-only aggregates
- `created_at`
- `updated_at`

Products are ordered by `title`.

`Ad`, `Brand`, `Store`, `Category`, and `Product` share the publication
fields. A record is publicly visible only when `is_published` is true, its
optional `published_at` time has passed, and its optional `unpublished_at`
time has not passed. Products also require their store, category, and brand to
be publicly visible. New records default to unpublished drafts.

The same full publication chain is enforced by cart addition, cart issue
reporting, checkout quoting, checkout confirmation, reviews, and catalog search.

When `compare_at_price` is provided, it must be greater than `default_price`.
The default price cannot be negative. These price rules are enforced by both
API validation and database constraints. `available_quantity` is
`stock_quantity - reserved_quantity`; stock filters and cart validation use
this available value. API and admin edits cannot reduce on-hand stock below
units already reserved by confirmed orders. The API calculates
`discount_percentage`; clients do not submit or store it:

```json
{
  "default_price": 150.0,
  "compare_at_price": 200.0,
  "discount_percentage": 25
}
```

Without a compare-at price, `compare_at_price` is `null` and
`discount_percentage` is `0`.

Products can be grouped as variants of one top-level product. A variant points
to its parent through `variant_parent_id` (or `variant_parent` on read) and
carries an optional `variant_label` such as `50ml`. A variant cannot reference
itself and a variant parent must itself be a top-level product. A product
with existing variants cannot become a child of another product. On public
detail responses, the `variants` array includes only currently published
family members with published store, brand and category; permissioned staff
can inspect unpublished family members. When fewer than two visible members
remain the array is empty; list responses keep the lightweight shape and return an empty
`variants` array. Cart and checkout lines still reference one product ID, so
each variant has its own price and stock. `average_rating` is `null` until the
product has reviews, and `reviews_count` is `0` until then.

Product API responses also contain a read-only `images` array with the
product's additional images:

```json
{
  "image": "http://localhost:8000/media/products/primary.jpg",
  "images": [
    {
      "id": 1,
      "image": "http://localhost:8000/media/products/front.jpg"
    },
    {
      "id": 2,
      "image": "http://localhost:8000/media/products/back.jpg"
    }
  ]
}
```

### ProductImage

Additional image belonging to one product:

- `product`
- `image`
- `created_at`
- `updated_at`

Deleting a product deletes its additional images. Additional images are
ordered by ID and can be managed inline on the product page in Django admin.
There is no separate public product-image endpoint.

Deleting a product referenced by order history returns HTTP `409`; historical
order items protect their product relationship.

### ProductReview

Customer review for a product:

- `product`
- `user`
- `rating` from 1 to 5
- `description`
- `created_at`
- `updated_at`

Each user can review a product once. All review API requests require a
registered user's Bearer access token; guest tokens are not accepted.
Authenticated customers can read other customers' reviews for published
products, including `user_id`, `user_full_name`, `user_image`, and the existing
`reviewer_name` alias. `user_image` is the author's current profile photo URL
(or `null` when no photo is set). It is read-only and changes when the author's
profile photo changes. No email or phone number is exposed.

To create a review, send `product_id`, `rating` (1–5), and `description`
to `POST /api/reviews/`. The server sets the author from the authenticated
user; the reviewer identity fields are read-only. The user must have an
order item for the exact product in an order with status `delivered`.
Payment reconciliation is independent of delivery. Otherwise the API
returns HTTP `400` with a `product_id` validation error.

Only the reviewer or appropriately authorized staff can edit or delete
a review. Admin reviewers moderate existing reviews; they cannot create a
review or change its author or associated product directly in admin. The database enforces the rating range and one-review-per-user
rule. The verified-purchase requirement applies to new reviews created via
the API; existing review records are retained.

### WishlistItem

Authenticated customer wishlist entry:

- `user`
- `product`
- `created_at`

Each customer can add a product once; duplicates return HTTP `409` with the
`wishlist_item_exists` code. Only available products can be added. Wishlist
responses are always owner-scoped and are never visible to other customers or
guest sessions.

New product assignments use a leaf category (one with no children), consistently
in the API and admin form. Existing products may retain a category that later
gains subcategories. SKUs submitted through the catalog write API are normalized
to uppercase and checked for duplicates before persistence, including races
with another write. Stock quantity is the on-hand total, including reserved
units; available quantity is on-hand minus reserved. Staff change forms lock
the product before editing to avoid overwriting a concurrent reservation.

## API Routes

Catalog routes are mounted at the API root:

```http
/api/
```

Available viewsets:

| Resource | Collection route | Detail route | Write access |
| --- | --- | --- | --- |
| Ads | `/api/ads/` | `/api/ads/{id}/` | Admin |
| Brands | `/api/brands/` | `/api/brands/{id}/` | Admin |
| Stores | `/api/stores/` | `/api/stores/{id}/` | Admin |
| Categories | `/api/categories/` | `/api/categories/{id}/` | Admin |
| Products | `/api/products/` | `/api/products/{id}/` | Admin |
| Related products | `/api/products/{id}/related/` | — | Public |
| Reviews | `/api/reviews/` | `/api/reviews/{id}/` | Verified purchaser; owner or authorized staff for updates/deletes |
| Wishlist | `/api/wishlist/` | `/api/wishlist/{id}/` | Authenticated owner |

Collections support `GET` and `POST`; detail routes support `GET`, `PUT`,
`PATCH`, and `DELETE`. Catalog reads are public except reviews and wishlist,
which require authentication. Catalog management writes require staff and
the relevant model permission (add, change, or delete). Drafts require the
view permission to read, but can be changed or deleted using the corresponding
write permission without granting additional read access.
Category writes use `title` and optional `parent`, and product writes use
`store_id`, `category_id`, `brand_id`, and optional `variant_parent_id`. Uploaded
images require `multipart/form-data`.

`GET /api/products/{id}/related/` returns up to eight other published products
from the same category, ordered by featured status then title, for
"Complete Your Routine" sections. The list uses the standard response envelope
and page-number pagination. Wishlist routes accept `GET`, `POST`, and `DELETE`;
`POST` takes `product_id` and wishlist items reference the product by
`product_id`.

Product responses reference catalog relations by ID instead of nesting them,
for example:

```json
{
  "id": 42,
  "title": "Cleanser",
  "store_id": 3,
  "category_id": 7,
  "brand_id": 1
}
```

Resolve those IDs against the brand, store, and category endpoints when a
localized display title is needed.

Review reads and writes require an authenticated registered user.
Creating a review requires a matching delivered order item. Updating or
deleting a review is limited to the review owner or authorized staff.
Concurrent attempts to create the same review return HTTP `409` rather than a
server error.

Create a review with `product_id`, `rating`, and `description`. Review lists can
be filtered by exact `product` ID. Filtering by reviewer identity remains
unsupported. A review's product and author cannot be changed after creation.

## Global Catalog Search

The public search endpoint searches the customer-facing catalog:

```http
GET /api/search/?q=rose
```

It searches every configured translation, independently of the response
language:

- Product `title` and `description`
- Category `title`
- Brand `title`
- Store `title`
- Ad `title` and `subtitle`

User accounts, guest sessions, reviews, OTPs, tokens, and other internal
records are intentionally excluded. Each result has a `type` value of
`product`, `category`, `brand`, `store`, or `ad`, followed by that model's
normal API fields.

The `q` parameter is required after whitespace is trimmed and must contain
between 2 and 100 characters. Restrict a request to one or more public result
types with a comma-separated allowlist:

```http
GET /api/search/?q=rose&types=product,brand,store,ad
```

Unknown result types return HTTP `400`. Results are ranked by exact title,
title prefix, partial title, then description or subtitle match. Ties are
stable, with products before categories, brands, stores, and ads.

Search uses the standard response envelope and page-number pagination. Its
`page_size` is capped at `50`, even when a larger value is requested.

`Accept-Language` controls only the serialized output. For example, an Arabic
query can return an English response:

```http
GET /api/search/?q=ورد
Accept-Language: en
```

Use `Accept-Language: all` to include every translation field in each result.
The endpoint is IP-throttled using `CATALOG_SEARCH_THROTTLE_RATE`, which
defaults to `30/minute`.

## Localized Responses

Send `Accept-Language: en` or `Accept-Language: ar` for one localized value.
On catalog collection routes and global search, `Accept-Language: all` keeps
the normal field and adds suffixed values such as `title_en` and `title_ar`.
Detail and write responses retain the single-language shape.

## Filtering

Brand, store, category, and product lists support ownership and translated
title filters:

```http
GET /api/brands/?title=وصلة
GET /api/stores/?title=القاهرة
GET /api/categories/?title=Beauty
GET /api/categories/?title=الجمال
GET /api/products/?title=cleanser
GET /api/products/?category=7
GET /api/products/?store=3
GET /api/products/?brand=1
GET /api/products/?on_sale=true
GET /api/products/?is_featured=true
GET /api/products/?category_title=Beauty
GET /api/products/?store_title=القاهرة
GET /api/products/?brand_title=wasla
GET /api/products/?q=cleanser
GET /api/products/?min_price=100&max_price=500
GET /api/products/?in_stock=true
GET /api/products/?sort=featured
GET /api/products/?sort=-price
GET /api/products/?is_newest=true
GET /api/products/?is_best_seller=true
```

The product `category`, `category_id`, and `category_title` filters include
the selected categories and every descendant. Category lists additionally accept `root=true|false`
and exact `parent=<id>` filters to build navigation trees. `on_sale=true`
returns products with a compare-at price, `is_featured=true` returns featured
products, and `sort=featured` orders featured products first.

Translated title filters inspect all configured languages independently of
`Accept-Language`, so English and Arabic filter values work with `en`, `ar`,
or `all` responses. The product `category_title` filter matches category titles
exactly before expanding their subtrees; the other title filters are
case-insensitive partial matches. Prefer stable IDs when building category and
brand links, since translated titles can change.

Category and brand filters support multiple selections. Repeat an ID parameter
or pass comma-separated IDs; repeat title parameters (a title may itself contain
a comma). Selections within the same parameter are combined with OR; different
parameters, such as category and brand, are combined with AND. Overlapping
category subtrees do not duplicate products or inflate pagination counts.

```http
GET /api/products/?category_id=7,12&brand_id=1&brand_id=3
GET /api/products/?category_title=Skin%20Care&category_title=Hair%20Care
GET /api/products/?brand_title=Luma&brand_title=Wasla
```

Existing single-value queries and the `category` / `brand` aliases remain
supported. Invalid IDs return a validation error; unknown categories return
no results for that selection. Public publication rules still apply to the
filtered products.

Filters can be combined with pagination query parameters:

```http
GET /api/products/?in_stock=true&page_size=20
```
