# Cart, Checkout, and Orders

The `order` app provides the MVP purchase flow for registered customers and
guest carts. Prices and availability always come from the catalog; order lines
and delivery addresses are copied into immutable snapshots at confirmation.

## Ownership

A cart belongs to exactly one registered user or guest session. Guest requests
use `X-Guest-Token`; registered requests use the normal JWT bearer token. Call
`POST /api/cart/merge/` with both headers after login to merge the guest cart
into the customer cart. Quantities are added, and unavailable quantities remain
visible as cart issues rather than being silently removed.

Addresses and orders are always filtered to the authenticated customer. Staff
can view all orders and perform valid status transitions.

## Endpoints

- `GET/DELETE /api/cart/` reads or clears the current cart.
- `POST/DELETE /api/cart/items/` adds a line or clears all lines. Send an
  `Idempotency-Key` when adding so a network retry cannot duplicate quantity.
- `PATCH/DELETE /api/cart/items/{id}/` changes or removes an owned line.
- `POST /api/cart/merge/` merges the current guest cart after login.
- `GET/POST /api/addresses/` and `GET/PATCH/DELETE /api/addresses/{id}/`
  manage the customer's address book.
- `GET /api/delivery-areas/` lists enabled delivery areas and their fixed fees.
- `POST /api/checkout/quote/` validates the cart, address, COD payment method,
  stock, cart version, and optional `promo_code`. Quotes expire after 15 minutes.
- `POST /api/checkout/confirm/` confirms a quote. It requires an
  `Idempotency-Key` header.
- `GET /api/orders/` and `GET /api/orders/{id}/` return order snapshots.
- `POST /api/orders/{id}/cancel/` cancels a confirmed order.
- `POST /api/orders/{id}/transition/` is staff-only and advances one valid
  fulfillment step.

All responses use the shared API envelope. Money is returned as numeric decimal
values and the currency is EGP.

## Inventory and Lifecycle

Checkout confirmation runs in one database transaction and locks the customer,
cart, quote, and affected products. It creates one order for an idempotency key,
reserves stock, snapshots prices and the address, and clears the cart only after
all validation succeeds.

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
Shipping converts the reservation into an on-hand stock deduction. Every status
change creates an order event. Admin users can apply the same guarded transitions
from the Django admin order list.

The MVP supports cash on delivery only. Cards, pickup, loyalty points, automatic
geocoding, courier integrations, and multi-merchant organization fields are
intentionally excluded until their business rules are approved.

## Verification

Run the focused suite with SQLite:

```bash
DATABASE_TYPE=sqlite3 SQLITE_NAME=/tmp/wasla-tests.sqlite3 \
  python manage.py test apps.order
```

The tests cover guest and customer ownership, cart merging and stock conflicts,
address isolation, quote changes, idempotent confirmation, snapshots,
cancellation, stock release, fulfillment transitions, and COD-only checkout.
