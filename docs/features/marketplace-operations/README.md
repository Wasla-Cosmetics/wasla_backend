# Marketplace Operations and Release Checklist

The running application and migrations are the source of truth. Wasla is a
marketplace platform with a centrally administered catalog, not a separate
seller-account or multi-merchant settlement implementation. The historical
planning document is decision history rather than an API specification.

## Implemented boundaries

| Role | Existing access |
| --- | --- |
| Anonymous visitor | Published catalog/search, delivery areas, guest session creation, registration, public forms, limited order tracking with matching order number and shipping phone. |
| Guest session | Its own cart, checkout with inline addresses, and orders while its token is valid; no wishlist, reviews, address book or customer profile. |
| Authenticated customer | Own profile, address book, wishlist, cart, checkout and orders; authenticated reviews of visible products; may review an exact delivered order item once. |
| Staff | Model-permission-scoped catalog, customer and order operations; cross-customer order actions require `orders.change_order`. |
| Superuser | All administrative model permissions, staff and group administration; still subject to order and stock lifecycle safeguards. |

A store is a catalog relation, not a seller login or ownership boundary.
There are no separate sellers, merchant offers, commission settlement, refund
or dispute APIs, card gateways, automated carrier integrations, or order
notification jobs in this repository. OTP delivery, newsletter subscription,
and contact submissions are the existing communication-related capabilities.

## Workflows

1. Staff create and publish brands, stores, categories and products. Products
   reference each owner independently; availability checks all four publication
   windows. Stock on hand includes reserved units.
2. Visitors browse and optionally obtain a guest token. Customers register,
   complete registration OTP, or log in with an existing account. Their guest
   cart can be merged with their authenticated cart.
3. Registered customers and guests add products and review cart issues. They
   submit a saved or inline delivery address respectively, cart version,
   optional promo/billing address and COD payment method for a 15-minute quote.
   Guests may supply an optional email and explicit channel consent, which are
   snapshotted without creating an account or subscribing to a newsletter.
4. Confirmation uses an owner-scoped idempotency key, rechecks quoted price,
   quantity, availability, selected area and promo, reserves stock, creates an
   immutable order snapshot and clears the cart in one transaction.
5. A confirmed order can be cancelled and releases its reservation exactly
   once. Authorized fulfillment staff advance confirmed → processing → packed
   → shipped → delivered. Shipping deducts on-hand stock and releases the
   matching reservation. COD collection is a separate idempotent staff action
   permitted only for shipped or delivered orders.
6. A delivered customer's exact purchased product qualifies for one review.
   Staff moderate existing reviews; customer identity comes from authentication.
   Other users may read reviews only through the authenticated review API.

For route schemas and details, use [authentication](../authentication/README.md),
[catalog](../catalog/README.md), [orders](../orders/README.md), and
[API behavior](../api-behavior/README.md).

## Release checklist

- Test a backup/restore of PostgreSQL and media; apply migrations first in
  staging. Review inactive legacy users after migration 0004; do not mass
  reactivate them.
- Use the pinned Python 3.12 runtime and production dependency lock; run Django
  checks, migration drift checks, the complete PostgreSQL suite (including
  concurrent stock reservation), formatting, lint and type checks.
- Compile Arabic message files, and run both the admin visual and container
  integration tests. Validate the real host Nginx configuration with
  `nginx -t`, and verify health at the Django, Compose Nginx and public HTTPS
  endpoints.
- Run the dependency audit; see `scripts/audit_dependencies.py` for the
  existing version-scoped, expiring Pillow exception.
- Verify TLS certificate configuration, trusted proxy chain, CORS origins,
  real SMTP/SMS OTP delivery and rate limits in staging. Keep development
  static OTP and Mailpit isolated from real customer traffic.
- Schedule the existing `cleanup_expired_quotes` command periodically
  (preview with `--dry-run`); monitor failed/expired checkout and inventory
  conflicts. Avoid direct model/SQL edits to order states or reservations.
- Confirm actual permissions on staff groups, test customer isolation, and
  restrict audit logs and operational customer data to authorized roles.
- Deploy the revision verified by CI, check service health, and retain the
  previous deployment and a tested backup for recovery.

Framework references:
[Django deployment checklist](https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/),
[Django database transactions](https://docs.djangoproject.com/en/6.0/topics/db/transactions/),
[DRF permissions](https://www.django-rest-framework.org/api-guide/permissions/),
[Docker Compose health and startup](https://docs.docker.com/compose/how-tos/startup-order/).
