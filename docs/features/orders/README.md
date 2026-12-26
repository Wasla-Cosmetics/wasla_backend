# Cart, Checkout, and Orders

The `orders` app provides the purchase flow for registered customers and
guest sessions. Prices and availability always come from the catalog; order lines
are copied into immutable snapshots at confirmation, while the selected delivery
address is snapshotted when its checkout quote is created.

## Ownership

A cart belongs to exactly one registered user or guest session. Guest requests
use `X-Guest-Token`; registered requests use the normal JWT bearer token. Call
`POST /api/cart/merge/` with both headers after login to merge the guest cart
into the customer cart. Quantities are added, and unavailable quantities remain
visible as cart issues rather than being silently removed.

Saved addresses are limited to registered customers. Orders and quotes are
scoped to the requesting registered user or the requesting guest session. Staff
with `view_order` can view all orders. Cross-customer cancellation and
fulfillment transitions require `change_order`; `is_staff` alone does not grant
order access. The address book itself is owned by the accounts app; see
[Authentication](../authentication/README.md#address-book).

Guests can complete checkout without an account by sending their existing
`X-Guest-Token` and inline shipping details. Guests cannot use saved address
IDs or access another owner's orders. After login, merging the cart invalidates
unconfirmed guest quotes; completed orders are not transferred. Guests can
list, view and cancel their own confirmed orders while their token is valid.
When the guest session expires and is deleted, guest orders and their quote
snapshots remain available to authorized staff, but no guest can retrieve the full
orders with an expired or new token. A separate limited order-tracking lookup is
available using the order number and delivery phone. Cart endpoints are
throttled per authenticated user, guest token, or
client IP (`CART_THROTTLE_RATE`, default `120/minute`); checkout quote and
confirmation use a stricter per-owner scope (`CHECKOUT_THROTTLE_RATE`, default
`20/minute`).

## Endpoints

- `GET/DELETE /api/cart/` reads or clears the current cart.
- `POST/DELETE /api/cart/items/` adds a line or clears all lines. Send an
  `Idempotency-Key` when adding so a network retry cannot duplicate quantity.
  Cart lines reference their product as `product_id` alongside price,
  availability, line total, and any line issues.
- `PATCH/DELETE /api/cart/items/{id}/` changes or removes an owned line.
- `POST /api/cart/promo/` previews a promo code against the current cart without
  creating a quote. It returns `promo_code`, `discount_percent`, `subtotal`,
  `discount`, `total`, and `currency`.
- `POST /api/cart/merge/` merges the current guest cart after login.
- `GET /api/delivery-areas/` lists enabled delivery areas, their fixed fees,
  and their `min_delivery_days` / `max_delivery_days` estimates.
- `POST /api/checkout/quote/` validates the cart, address, COD payment method,
  stock, cart version, and optional `promo_code`. Registered customers use
  `address_id`, optional `billing_address_id`, and optional
  `marketing_email` / `marketing_whatsapp` consent flags. Guests use
  `shipping_address` and optional `billing_address` objects, optional `guest_email`,
  and optional channel-specific marketing consent. Quotes expire
  after 15 minutes.
- `POST /api/checkout/confirm/` confirms a quote. It requires an
  `Idempotency-Key` header of at most 255 characters. Cart-addition keys use
  the same limit.
- `GET /api/orders/` and `GET /api/orders/{id}/` return order snapshots.
  The list supports exact `status` and `number` filters within the caller's existing scope.
- `POST /api/orders/track/` returns limited fulfillment information when the
  order number and original shipping phone match, without requiring a session.
- `POST /api/orders/{id}/cancel/` cancels a confirmed order.
- `POST /api/orders/{id}/transition/` is staff-only and advances one valid
  fulfillment step. Shipping accepts optional `shipping_company` and
  `tracking_number` values.
- `POST /api/orders/{id}/collect-payment/` is staff-only with `change_order`
  and records COD payment collection for a shipped or delivered order.

All responses use the shared API envelope. Money is returned as numeric decimal
values and the currency is `DEFAULT_CURRENCY` (EGP by default).

## Checkout scenarios

Both scenarios use the same two endpoints. Get the current `version` from
`GET /api/cart/` and use it as `cart_version`.

### Registered customer

Send `Authorization: Bearer <access-token>` and select an owned address from
the address book.

```json
{
  "address_id": 12,
  "cart_version": 3,
  "payment_method": "cod"
}
```

Optionally include `billing_address_id`, `promo_code`, and the account marketing
preference flags. Inline guest addresses are not accepted for this scenario.

### Guest customer

Create a guest session with `POST /api/guest-users/` if one does not exist,
then use its `session_key` as `X-Guest-Token` for cart, checkout and order requests.
No registration, login, or saved address is required. Select an enabled area
from `GET /api/delivery-areas/`.

```json
{
  "cart_version": 3,
  "payment_method": "cod",
  "guest_email": "guest@example.com",
  "marketing_email": true,
  "marketing_whatsapp": false,
  "shipping_address": {
    "recipient_name": "Guest Customer",
    "phone": "01000000009",
    "area_id": 1,
    "address_line": "10 Main Street",
    "building": "2",
    "notes": "Second floor"
  }
}
```

`recipient_name`, `phone`, `area_id`, and `address_line` are required.
`building` and `notes` are optional. To use a different billing address,
include `billing_address` with the same structure; otherwise the shipping
snapshot is reused. Saved address IDs are not accepted. `guest_email` is an
optional normalized email address, accepted only for guests. Both marketing
flags are optional and default to false for guests. Email consent requires a
valid `guest_email`; WhatsApp consent refers to the required shipping phone.
Guest contact details and explicit channel consent are snapshotted on the
quote and confirmed order as `guest_email`, `guest_marketing_email`, and
`guest_marketing_whatsapp`. This does not create an account, saved address,
newsletter subscription, or send messages; authenticated checkout continues
to update the account's own marketing preferences. Confirmed snapshots survive
guest-session expiry and cleanup.

### Confirm either scenario

Send `POST /api/checkout/confirm/` with the same owner credential used to
create the quote, a unique `Idempotency-Key` header, and the returned quote ID:

```json
{
  "quote_id": "00000000-0000-4000-8000-000000000001"
}
```

A successful confirmation returns the order snapshot (201). Retrying the same
key and payload for the same owner returns that order (200). Missing or expired
credentials are rejected (401), another owner's quote/order is not found (404),
and stale quotes/cart changes or idempotency conflicts require review (409).
Guests retain the same token for their order history and cancellation. If the
client also sends a valid Bearer token, registered-customer authentication
takes precedence, as with the existing cart flow.

## Order tracking

The tracking form is available to registered customers and guests, including
guests whose session has expired. Send the full order `number` UUID returned
at confirmation and the delivery phone captured in the shipping snapshot:

```http
POST /api/orders/track/
Content-Type: application/json
```

```json
{
  "number": "00000000-0000-4000-8000-000000000001",
  "phone": "01000000009"
}
```

The response's `data` contains the order number, current fulfillment status,
shipping company and tracking number (blank until supplied), minimum and
maximum delivery days from the original quote, creation/update timestamps,
and ordered events with `to_status` and `created_at`. It does not include
the customer's name, contact data, addresses, prices, products, order notes,
payment information, or internal event reasons. Use the same phone number as
checkout; whitespace, parentheses, hyphens and international `00` prefixes
are normalized. Missing orders and incorrect delivery phones receive the same
404 response. Lookup attempts are throttled separately per IP and per order
number (`ORDER_TRACKING_THROTTLE_RATE`, default `20/hour`). Full order history,
details, and cancellation still require the owning session or an authorized
staff account; tracking is read-only and does not restore guest access.

## Inventory and Lifecycle

Checkout confirmation runs in one database transaction and locks the user or guest
session, cart, quote, and affected products. It creates one order for an idempotency key,
reserves stock, snapshots prices and the address, and clears the cart only after
all validation succeeds. Quote creation serializes customer and address
updates; product quantity and order amount inputs must fit the database's
supported integer/decimal ranges. Concurrent cart changes or removal of an
item return a conflict/not-found response rather than restoring a deleted
line.

The delivery address is copied when the quote is created. Editing the address
book afterward cannot silently change an existing quote or the resulting order.
When a separate registered or guest billing address is supplied it is
snapshotted separately; otherwise
the shipping address snapshot is reused as the billing snapshot. Both address
snapshots include the area name, area ID, and delivery ETA range. Quote and
order lines also snapshot the product image and `variant_label` alongside title
and price. Quotes retain the selected delivery area's ID in the address snapshot.
Confirmation revalidates that original area (not a subsequently edited
address's area) and its promo code. Inactive/missing areas or changed/expired
promos return a conflict and reserve no stock. The quoted delivery fee and
address snapshot remain unchanged. The currency is also stored on the quote;
if the configured currency changes, confirmation requires a new quote.
Orders retain their confirmed currency, including idempotent retries.
Migration 0004 copies existing order currencies to their quotes and expires
unconfirmed legacy quotes (their currency was not recorded). Expired quotes that were not converted into orders can be removed with
`python manage.py cleanup_expired_quotes` (add `--dry-run` to preview).

Delivery fees are zero when the product subtotal meets
`FREE_SHIPPING_THRESHOLD` (default `4000` EGP) and the threshold is positive;
otherwise the selected area's `delivery_fee` applies. Catalog availability
includes the product and its category, store, and brand; a product hidden
anywhere in that chain cannot be added or checked out.

An active promo code applies its percentage discount to the product subtotal,
before delivery fees and tax. Codes are case-insensitive for customers and are
normalized to uppercase in storage. Optional start and expiry times are checked
when the quote is created and again when it is confirmed. The code and monetary
discount are copied onto the order so later promo edits cannot alter history.
Promo codes are managed from Django admin; usage limits and customer-specific
campaign rules are intentionally outside this simple implementation.

The supported lifecycle is:

```text
confirmed → processing → packed → shipped → delivered
    └──────→ cancelled
```

Cancellation is allowed only while confirmed and releases the reservation.
Shipping converts the reservation into an on-hand stock deduction and stores
the optional carrier and tracking number on the order. Every status change
creates an order event. Authorized admin users can apply the same guarded
transitions and cancel confirmed orders from the Django admin order list.
Bulk actions roll back completely if any selected order is ineligible. Staff cannot create or delete orders, change
inventory flags, or add/delete order items or events directly in admin.
Existing carrier and tracking information is preserved when shipping without
new values. If a reservation is inconsistent, cancellation or shipping fails
atomically instead of producing negative inventory. Because the implemented payment method is COD,
payment stays `pending` until staff explicitly record collection with
`POST /api/orders/{id}/collect-payment/` or the admin action; collection is
allowed for shipped or delivered orders and is idempotent.

The current implementation supports cash on delivery only. Cards, returns and
refunds, pickup, loyalty points, automatic geocoding, courier integrations, and
multi-merchant organization fields are intentionally excluded until their
business rules are approved.

## Verification

Run the focused suite with SQLite:

```bash
DATABASE_TYPE=sqlite3 SQLITE_NAME=/tmp/wasla-tests.sqlite3 \
  python manage.py test apps.orders
```

The tests cover guest and customer ownership, cart merging and stock conflicts,
address isolation, guest and registered checkout, quote changes, owner-scoped
idempotency, guest expiry and history retention, snapshots, cancellation,
stock release, fulfillment transitions, and COD-only checkout.
