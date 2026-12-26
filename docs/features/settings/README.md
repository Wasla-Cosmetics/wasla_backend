# Settings Environments

The selected settings file is controlled by `ENV`.

## Environment File

Create your local `.env` file:

```bash
cp .env.example .env
```

Main variables:

```env
# Project Configuration
SERVER_NAME=local_wasla_backend_server
DJANGO_IMAGE=wasla_backend:latest
DJANGO_PORT=8000
COMPOSE_PROFILES=mailpit
MAILPIT_SMTP_PORT=1025
MAILPIT_UI_PORT=8025
ENV=local
SECRET_KEY=change-me
ALLOWED_HOSTS=localhost,127.0.0.1,0.0.0.0
CSRF_TRUSTED_ORIGINS=
CORS_ALLOWED_ORIGINS=
TRUSTED_PROXY_COUNT=1
DEBUG=True
AUTH_OTP_TTL_MINUTES=5
AUTH_OTP_RESEND_SECONDS=60
AUTH_OTP_MAX_ATTEMPTS=5
AUTH_OTP_STATIC_CODE=777777
AUTH_OTP_DELIVERY_BACKEND=apps.accounts.otp.EmailOtpDeliveryBackend
AUTH_OTP_WEBHOOK_URL=
AUTH_OTP_WEBHOOK_TOKEN=
AUTH_OTP_WEBHOOK_TIMEOUT_SECONDS=10
AUTH_IP_THROTTLE_RATE=20/minute
AUTH_PHONE_THROTTLE_RATE=5/minute
GUEST_USER_THROTTLE_RATE=10/hour
CATALOG_SEARCH_THROTTLE_RATE=30/minute
PUBLIC_FORM_THROTTLE_RATE=20/hour
FREE_SHIPPING_THRESHOLD=4000
DEFAULT_CURRENCY=EGP
CART_THROTTLE_RATE=120/minute
CHECKOUT_THROTTLE_RATE=20/minute
ORDER_TRACKING_THROTTLE_RATE=20/hour
GUEST_USER_TTL_DAYS=30
PASSWORD_RESET_TIMEOUT=600
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=mailpit
EMAIL_PORT=1025
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
EMAIL_USE_TLS=False
EMAIL_USE_SSL=False
EMAIL_TIMEOUT_SECONDS=10
DEFAULT_FROM_EMAIL=no-reply@wasla.local

# Database Selection
# Use postgres with docker compose. Use sqlite3 for local-only Django commands.
DATABASE_TYPE=postgres

# Postgres Configuration
POSTGRES_DB=wasla
POSTGRES_USER=admin
POSTGRES_PASSWORD=password
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_HOST_PORT=4404

# SQLite Configuration
SQLITE_NAME=db.sqlite3
```

`DATABASE_TYPE` supports:

- `postgres`
- `sqlite3`

For local commands without Docker, use SQLite:

```env
DATABASE_TYPE=sqlite3
SQLITE_NAME=db.sqlite3
```

Boolean environment values accept `1`, `true`, `yes`, or `on`
case-insensitively; other supplied values are false. Comma-separated host and
origin settings are trimmed and empty entries are ignored.

The local template intentionally omits deployed security overrides such as
`SECURE_SSL_REDIRECT` and `SECURE_HSTS_SECONDS`. This lets staging and
production retain their secure defaults if the template is used as a starting
point.

## Ngrok And CSRF

When using Django admin or browser form POST requests through ngrok, include the
ngrok host in `ALLOWED_HOSTS` without a scheme and in `CSRF_TRUSTED_ORIGINS`
with the `https://` scheme.

Example:

```env
ALLOWED_HOSTS=localhost,127.0.0.1,0.0.0.0,vocal-duckling-steadily.ngrok-free.app
CSRF_TRUSTED_ORIGINS=https://vocal-duckling-steadily.ngrok-free.app
```

## Supported ENV Values

- `local`
- `dev` or `development`
- `stage` or `staging`
- `prod` or `production`

Any other value is rejected at startup instead of silently falling back to
local settings.

`ENV=development` is the deployed dev environment: it defaults to
`DEBUG = False` and requires a strong `SECRET_KEY` of at least 50 characters,
while still defaulting `AUTH_OTP_STATIC_CODE` to `777777` as described below.

## Deployed Settings

Staging and production settings share the same deployed baseline and both
default HSTS to one year:

- Set `DEBUG = False`.
- Require a strong `SECRET_KEY` of at least 50 characters.
- Require `ALLOWED_HOSTS`. The internal loopback host `127.0.0.1` is automatically allowed for Compose readiness checks.
- Require a configured OTP delivery backend.
- Enable secure cookie settings.
- Redirect HTTP to HTTPS by default.
- Support `CSRF_TRUSTED_ORIGINS` and `CORS_ALLOWED_ORIGINS`.
- Apply a one-year HSTS default in staging and production.
- Include all subdomains in HSTS and advertise preload eligibility by default.
- Require an explicit trusted reverse-proxy count so client IP throttles ignore
  spoofed `X-Forwarded-For` prefixes.

Only enable the deployed HSTS defaults after confirming that the parent domain
and every relevant subdomain will remain HTTPS-only permanently. The deployment
workflow records both settings explicitly in each generated environment file.

The included webhook delivery backend sends `{ "phone": ..., "otp": ... }` to
an HTTPS provider endpoint using the configured bearer token. Staging and
production both default HSTS to one year so the preload directive remains
eligible.

Deployed environments accept only the provided email and webhook OTP backends.
The email backend requires Django's SMTP backend, SMTP credentials, and exactly
one of TLS or SSL. The webhook backend requires an HTTPS URL and bearer token.

To deliver OTPs through a real SMTP service instead, select
`apps.accounts.otp.EmailOtpDeliveryBackend` and configure the `EMAIL_*`
settings. Do not use Mailpit outside development.

Example:

```env
ENV=production
SECRET_KEY=replace-with-a-random-secret-of-at-least-fifty-characters
ALLOWED_HOSTS=api.example.com
CSRF_TRUSTED_ORIGINS=https://api.example.com
TRUSTED_PROXY_COUNT=2
AUTH_OTP_DELIVERY_BACKEND=apps.accounts.otp.WebhookOtpDeliveryBackend
AUTH_OTP_WEBHOOK_URL=https://sms-provider.example.com/otp
AUTH_OTP_WEBHOOK_TOKEN=replace-with-a-secret
```

## Deployment OTP Providers

The `dev` deployment always uses Mailpit and does not require webhook or SMTP
credentials. Staging and production default to the HTTPS webhook backend and
remain fail-closed until their provider configuration exists.

| GitHub configuration | Staging | Production | Storage |
| --- | --- | --- | --- |
| Webhook URL | `STAGE_OTP_WEBHOOK_URL` | `MASTER_OTP_WEBHOOK_URL` | Variable |
| Webhook bearer token | `STAGE_OTP_WEBHOOK_TOKEN` | `MASTER_OTP_WEBHOOK_TOKEN` | Secret |

To select real SMTP email delivery later, set the environment-specific
`*_OTP_DELIVERY_BACKEND` variable to
`apps.accounts.otp.EmailOtpDeliveryBackend` and configure:

| Setting suffix | Example | Storage |
| --- | --- | --- |
| `EMAIL_HOST` | `smtp.example.com` | Variable |
| `EMAIL_PORT` | `587` | Variable |
| `EMAIL_USE_TLS` | `True` | Variable |
| `EMAIL_USE_SSL` | `False` | Variable |
| `DEFAULT_FROM_EMAIL` | `no-reply@example.com` | Variable |
| `EMAIL_HOST_USER` | SMTP account username | Secret |
| `EMAIL_HOST_PASSWORD` | SMTP account password | Secret |

Prefix every name with `STAGE_` or `MASTER_`, matching the target GitHub
environment. SMTP username and password are required for deployed email
delivery. Exactly one of `EMAIL_USE_TLS` and `EMAIL_USE_SSL` must be true;
Mailpit remains unauthenticated and development-only.

## Deployment Branches

The deployment workflow maps branches to settings and default checkout paths:

| Branch | `ENV` | Default path | API port | PostgreSQL port | OTP default |
| --- | --- | --- | --- | --- | --- |
| `dev` | `development` | `/home/dev/wasla_backend` | `8000` | `5432` | Mailpit email |
| `stage` | `staging` | `/home/stage/wasla_backend` | `8001` | `5433` | HTTPS webhook |
| `master` | `production` | `/home/prod/wasla_backend` | `8002` | `5434` | HTTPS webhook |

Development does not require webhook credentials. Staging and production must
provide the configuration required by their selected backend. Each deployment
writes a mode-`600` `.env`, builds the verified commit, and waits for Compose
service health.

## Development Static OTP

`ENV=development` (the `dev` deployment) defaults `AUTH_OTP_STATIC_CODE` to
`777777`. Issued OTPs still go through the normal expiry, resend cooldown,
attempt limit, hashing, and Mailpit delivery flow, but the code is always
`777777`. Override it with the `AUTH_OTP_STATIC_CODE` environment variable.
Staging and production force `AUTH_OTP_STATIC_CODE` to an empty string so the
static code can never be enabled there.

## Marketplace configuration and verification

`DEFAULT_CURRENCY` is a three-letter currency code (default EGP).
`FREE_SHIPPING_THRESHOLD` is non-negative (zero disables free shipping).
Set the environment-specific GitHub Actions variables `DEFAULT_CURRENCY` and
`FREE_SHIPPING_THRESHOLD` to override deployment defaults (EGP and 4000)
without editing the generated deployment `.env`. Currency is a deployment-wide
catalog setting; change it only with a coordinated price review.
The checkout and cart rate limits are set by `CHECKOUT_THROTTLE_RATE` and
`CART_THROTTLE_RATE`. Public tracking uses `ORDER_TRACKING_THROTTLE_RATE`
independently per IP and order number. Timeout, OTP attempt, guest retention and proxy-count
settings are validated at startup. Do not change the operating currency while
unconfirmed checkout quotes exist without first expiring those quotes.

Set the optional GitHub Actions environment variables
`DEV_CORS_ALLOWED_ORIGINS`, `STAGE_CORS_ALLOWED_ORIGINS`, and
`MASTER_CORS_ALLOWED_ORIGINS` to the actual browser storefront origins.
The deployment job writes the selected value to the generated .env file.
These are origin URLs, not hosts, and are independent of CSRF trusted origins.

The host Nginx proxy must terminate HTTPS (or receive a trusted TLS-terminated
request), overwrite forwarded protocol and client IP headers, and forward to
the matching loopback Compose Nginx port. The checked-in host configuration is
a site-specific example; certificate provisioning and external ingress
configuration are deployment operations, not performed by Compose.
