# Authentication

Authentication routes are mounted under `/api/` and use bearer JWTs; the
customer address book is exposed at `/api/addresses/`.
Access tokens expire after 10 minutes; refresh tokens expire after 30 days and
rotate through `POST /api/token/refresh/`.

## API Routes

| Method | Route | Access | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/register/` | Public | Create an inactive account and send its registration OTP. |
| `POST` | `/api/verify-otp/` | Public | Activate registration or issue a password-reset token. |
| `POST` | `/api/login/` | Public | Issue access and refresh JWTs. |
| `POST` | `/api/token/refresh/` | Public | Rotate a valid refresh token. |
| `POST` | `/api/send-otp/` | Public | Request an OTP without disclosing account state. |
| `POST` | `/api/reset-password/` | Public | Reset a password with a reset token. |
| `GET`, `PUT`, `PATCH` | `/api/profile/` | User | Read or update the current profile. |
| `POST` | `/api/change-password/` | User | Change the current password. |
| `POST` | `/api/logout/` | User | Blacklist the submitted refresh token. |
| `POST` | `/api/delete-account/` | User | Delete the account after password confirmation. |
| `POST` | `/api/guest-users/` | Public | Create an expiring guest session. |
| `GET`, `POST`, `PATCH` | `/api/users/` | Permissioned staff | Manage users according to Django `view`, `add`, and `change` permissions; list results can be filtered by exact `phone`. |

Registration accepts `phone`, `full_name`, `password`, and an optional `email`.
The email is stored lowercased and is unique when present; multiple accounts may
leave it blank. `marketing_email` and `marketing_whatsapp` are boolean opt-ins
(default `false`) accepted on registration, profile updates, and checkout
quotes. Profile updates cannot change the phone number or password; use the
dedicated password endpoint instead.

### Profile photo

The user object returned by login, OTP verification, and the profile route
includes an optional `image` URL (`null` when no photo has been set).
An authenticated customer uploads or replaces their own photo using
`PATCH /api/profile/` with a multipart/form-data file field named `image`.
Supported formats: JPEG, PNG, WebP; maximum 5 MB and 4096 × 4096 pixels.
Use `PATCH /api/profile/` with JSON `{"image": null}` to remove the photo.
Replacing or removing it deletes the previous uploaded profile file after
the database transaction commits. Reviews show the author's current photo.
The photo is optional, and media URLs are served by the existing media storage.

Login accepts `phone` and `password`, or `email` and `password`. A phone number
sent in `phone` is normalized before lookup; an `email` value (or a `phone`
value containing `@`) is matched case-insensitively. Missing identifiers return
`400`, and unknown, wrong-password, and inactive accounts share the same generic
invalid-credentials error.

Google sign-in and passwordless email-OTP login are intentionally out of scope
for now; they require external provider credentials and client-side OAuth
handling. Phone OTP remains the only OTP-based flow.

## Address Book

The accounts app owns the customer address book at `/api/addresses/`:

| Method | Route | Access | Purpose |
| --- | --- | --- | --- |
| `GET`, `POST` | `/api/addresses/` | User | List or create owned addresses. |
| `GET`, `PATCH`, `DELETE` | `/api/addresses/{id}/` | User | Read, update, or delete an owned address. |

Addresses are always owner-scoped. A customer with at least one address has exactly one default; creating or selecting a new default clears the previous one, and the
default cannot be unset until another address becomes the default. Checkout
copies the selected address into an immutable snapshot when the quote is
created, so later address-book edits do not change existing quotes or orders.
New and updated address phone numbers are normalized and validated consistently
with guest checkout and public order tracking.

## OTP Flow

Registration and password reset use six-digit, purpose-bound OTPs. Only a
password hash of the OTP is stored, and the OTP is cleared after successful
verification or failed delivery. Authentication endpoints are throttled by
both client IP and normalized phone number.

For an inactive account that is explicitly pending registration,
`send-otp` issues a registration OTP. For an active account, it issues a
password-reset OTP. Disabled or deleted accounts cannot be activated using
registration OTPs. OTP issuance and verification lock the user record so
attempt counters, cooldowns, and single-use verification remain consistent
with concurrent requests. The successful resend response is generic; cooldown
or delivery errors may still return HTTP `429` or `503` respectively.

The `accounts.0004_registration_pending` migration restores pending status
only for inactive non-staff accounts with a usable password, no login history,
and an existing registration-purpose OTP. Older inactive rows without
unambiguous registration evidence remain inactive; review them manually before
reactivation rather than allowing OTP to bypass an administrative suspension.

Settings remain fail-closed with an unconfigured delivery backend until one is
selected. The provided Docker development configuration selects
`EmailOtpDeliveryBackend` and delivers messages to Mailpit. Open its local inbox
at `http://localhost:8025/` to read an OTP without an external provider.

In the development environment (`ENV=development`), the issued OTP code is
fixed to `777777` unless `AUTH_OTP_STATIC_CODE` overrides it. The normal
expiry, resend cooldown, attempt limit, and delivery flow still apply. Staging
and production force `AUTH_OTP_STATIC_CODE` off.

Staging and production refuse to start with the unconfigured backend. They can
use the email backend with a real SMTP service or the webhook backend for an SMS
provider. The webhook backend posts this payload to the configured HTTPS
endpoint:

```json
{
  "phone": "+201000000001",
  "otp": "654321"
}
```

It authenticates with `Authorization: Bearer <AUTH_OTP_WEBHOOK_TOKEN>`.

The email backend sends a plain-text verification message to the unique email
address stored on the user account. SMTP connection failures are returned as an
OTP delivery-unavailable response and the stored OTP is cleared. Because the
email backend needs a destination address, accounts registered without an email
can only receive OTPs when the webhook (SMS) backend is configured; otherwise
the request fails with HTTP `503` before the registration commits.

## Password Reset

The reset flow is deliberately separate from login:

1. `POST /api/send-otp/` with the phone number.
2. `POST /api/verify-otp/` with `action: "reset-password"`.
3. Read the short-lived `reset_token` from the response. No access or refresh
   token is returned at this step.
4. `POST /api/reset-password/` with `reset_token`, `password`, and
   `confirm_password`.

Login failures also use a generic response so the API does not disclose whether
a phone number belongs to an active account.

## Token Revocation

Access tokens carry the user's current token version. Changing or resetting a
password increments that version and blacklists the user's outstanding refresh
tokens. Deactivating the account invalidates it entirely. Logout validates that the
submitted refresh token belongs to the authenticated user before blacklisting
that token.

The customer-facing `delete-account` operation is a data-preserving
deactivation: it disables login, removes the usable password, clears OTP and
registration state, and revokes tokens. Password reset tokens are rechecked
under a database lock on save, and password changes/deactivation commit
together with token revocation. Admin password changes and changes to active
status also revoke outstanding sessions.

The staff API does not hard-delete user rows, preserving order ownership and
audit history. Staff with user-management permissions can manage customers;
only superusers can manage staff/superuser accounts and permission groups.
Django admin may hard-delete users only as a superuser and subject to protected
relationships. Customer addresses can be corrected by authorized staff, but
creation, deletion, ownership and default selection remain in the owner-scoped
address-book workflow. Guest session keys are bearer credentials and are not
exposed in Django admin.

## Guest Sessions

`POST /api/guest-users/` creates a guest session for clients that do not
yet have an account. Creation is rate limited per client IP, sessions expire
after the configured retention period, and expired rows are removed whenever a
new guest session is created. The response includes `expires_at`; send the
session key in `X-Guest-Token` while it remains valid.

Guest sessions are anonymous for registered-user permission checks. They can
use their own cart, checkout with inline delivery details, and order history
and cancellation while their guest token is valid. Completed orders survive
guest-session cleanup. A limited tracking lookup by order number and original
delivery phone remains available after cleanup; it does not grant access to full
order details or cancellation. Guests cannot create product reviews or call other
user-only endpoints.

Changing a customer's email invalidates any outstanding OTP issued to their
former contact details. Administrative phone/email changes also revoke existing
tokens. Login credential checks and token issuance share a transaction and lock
the customer row so a password hash upgrade cannot overwrite a concurrent reset.

## Throttling

Registration, login, OTP, reset, and token-refresh requests are throttled by
both trusted client IP and normalized phone number. Guest creation has its own
IP throttle. Rates are configured with `AUTH_IP_THROTTLE_RATE`,
`AUTH_PHONE_THROTTLE_RATE`, and `GUEST_USER_THROTTLE_RATE`.
