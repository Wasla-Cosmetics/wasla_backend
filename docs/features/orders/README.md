# Cart, Checkout, and Orders

The `orders` app provides the current purchase flow for registered customers and
guest carts. Prices and availability always come from the catalog; order lines
are copied into immutable snapshots at confirmation, while the selected delivery
address is snapshotted when its checkout quote is created.

## Ownership

A cart belongs to exactly one registered user or guest session. Guest requests
use `X-Guest-Token`; registered requests use the normal JWT bearer token. Call
`POST /api/cart/merge/` with both headers after login to merge the guest cart
into the customer cart. Quantities are added, and unavailable quantities remain
visible as cart issues rather than being silently removed.

Addresses and orders are always filtered to the authenticated customer. Staff
with `view_order` can view all orders. Cross-customer cancellation and
fulfillment transitions require `change_order`; `is_staff` alone does not grant
order access. The address book itself is owned by the accounts app; see
[Authentication](../authentication/README.md#address-book).

Guest checkout stays authentication-gated: guests build a cart with
`X-Guest-Token`, then register or log in and call `/api/cart/merge/` before
requesting a quote. Checkout never trusts guest-supplied customer or address
data. Cart endpoints are throttled per authenticated user, guest token, or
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
  stock, cart version, optional `promo_code`, optional `billing_address_id`, and
  optional `marketing_email` / `marketing_whatsapp` consent flags. Quotes
  expire after 15 minutes.
- `POST /api/checkout/confirm/` confirms a quote. It requires an
  `Idempotency-Key` header of at most 255 characters. Cart-addition keys use
  the same limit.
- `GET /api/orders/` and `GET /api/orders/{id}/` return order snapshots.
- `POST /api/orders/{id}/cancel/` cancels a confirmed order.
- `POST /api/orders/{id}/transition/` is staff-only and advances one valid
  fulfillment step. Shipping accepts optional `shipping_company` and
  `tracking_number` values.
- `POST /api/orders/{id}/collect-payment/` is staff-only with `change_order`
  and records COD payment collection for a shipped or delivered order.

All responses use the shared API envelope. Money is returned as numeric decimal
values and the currency is `DEFAULT_CURRENCY` (EGP by default).

## Inventory and Lifecycle

Checkout confirmation runs in one database transaction and locks the customer,
cart, quote, and affected products. It creates one order for an idempotency key,
reserves stock, snapshots prices and the address, and clears the cart only after
all validation succeeds. Quote creation serializes customer and address
updates; product quantity and order amount inputs must fit the database's
supported integer/decimal ranges. Concurrent cart changes or removal of an
item return a conflict/not-found response rather than restoring a deleted
line.

The delivery address is copied when the quote is created. Editing the address
book afterward cannot silently change an existing quote or the resulting order.
When `billing_address_id` is supplied it is snapshotted separately; otherwise
the shipping address snapshot is reused as the billing snapshot. Both address
snapshots include the area name, area ID, and delivery ETA range. Quote and
order lines also snapshot the product image and `variant_label` alongside title
and price. Quotes retain the selected delivery area's ID in the address snapshot.
Confirmation revalidates that original area (not a subsequently edited
address's area) and its promo code. Inactive/missing areas or changed/expired
promos return a conflict and reserve no stock. The quoted delivery fee and
address snapshot remain unchanged. Expired quotes that were not converted into orders can be removed with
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
creates an order event. Admin users can apply the same guarded transitions from
the Django admin order list. Staff cannot create or delete orders, change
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
address isolation, quote changes, idempotent confirmation, snapshots,
cancellation, stock release, fulfillment transitions, and COD-only checkout.
