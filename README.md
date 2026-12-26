# Wasla Backend

Django REST API for Wasla's bilingual storefront. It provides phone/JWT
authentication, development OTP delivery through Mailpit, a localized catalog,
catalog-wide search, advertisements, verified-purchase reviews, wishlists, carts,
promo codes, guest and registered COD checkout, order tracking, admin-managed
fulfillment, newsletter subscriptions, and contact submissions.

Wasla is operated as a marketplace platform. This repository currently
implements a single centrally managed catalog and a single order-fulfillment
flow; it does not contain separate seller accounts, offers, commissions,
payment-gateway integrations, refunds, disputes, courier integrations, or
order-notification delivery. Those capabilities must not be inferred from the
marketplace name or from historical planning documents.

Catalog ownership uses `Store → Product`, `Category → Product`, and
`Brand → Product`; products link directly to a store, category, and brand.
English and Arabic are supported, while translated filters and search inspect
both languages regardless of the response language.

## Quick Start

Create your local environment file:

```bash
cp .env.example .env
```

Start the Docker stack:

```bash
docker compose up --build
```

Useful URLs:

- Readiness check: `http://localhost:8000/health/`
- Admin: `http://localhost:8000/admin/`
- Mailpit: `http://localhost:8025/`

Create repeatable development data:

```bash
docker compose exec django python manage.py seed_catalog
```

The alternative non-Docker workflow uses Python 3.12 and SQLite; see
[Local Development](docs/features/local-development/README.md).

## Architecture

```text
Client
  └── Nginx
      └── Gunicorn + Uvicorn worker (ASGI)
          ├── accounts app ──────────── JWT, OTP, users, guest sessions, addresses
          ├── catalog app ───────────── catalog, reviews, wishlists, global search
          ├── orders app ────────────── carts, checkout, fulfillment
          └── core app ──────────────── audit logs, public forms, responses, pagination, commands
              ├── PostgreSQL (Docker/deployed environments)
              ├── SQLite (optional local workflow)
              └── Mailpit (development OTP email only)
```

The application exposes:

- `/api/` for authentication, the customer address book, catalog and review
  resources, and the purchasing flow.
- `/api/search/` for global public catalog search.
- `/admin/` for Django administration.
- `/health/` for application and database readiness checks.

Customers can access only their own profile, addresses, cart, checkout quotes,
and orders. Valid guest tokens support their own cart, checkout, and orders
without registration using inline delivery addresses. Guests may supply an
optional email and explicit marketing consent; a restricted order-tracking
lookup by order number and shipping phone is available without a session.
Staff access to
users, catalog records, reviews, and all-customer orders follows Django model
permissions; `is_staff` by itself grants only admin-site eligibility. Staff
user managers cannot alter privileged staff accounts or groups; only
superusers administer those accounts and their permissions.

All API responses use the shared response envelope documented in
[API Behavior](docs/features/api-behavior/README.md).

## Common Commands

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python -m black --check .
ruff check .
mypy
```

Run the same checks inside an active Docker stack by prefixing Django commands
with `docker compose exec django`, for example:

```bash
docker compose exec django python manage.py test
```

## Documentation

Feature and workflow documentation lives in focused README files:

- [Docker Workflow](docs/features/docker/README.md)
- [Local Development](docs/features/local-development/README.md)
- [Localization](docs/features/localization/README.md)
- [App Generation](docs/features/app-generation/README.md)
- [Settings Environments](docs/features/settings/README.md)
- [Development Commands](docs/features/development-commands/README.md)
- [API Behavior](docs/features/api-behavior/README.md)
- [Authentication](docs/features/authentication/README.md)
- [Catalog App](docs/features/catalog/README.md)
- [Cart, Checkout, and Orders](docs/features/orders/README.md)
- [Audit Logging](docs/features/audit-logging/README.md)
- [Marketplace Operations and Release Checklist](docs/features/marketplace-operations/README.md)

## Tech Stack

- Python 3.12
- Django 6
- PostgreSQL 17 for Docker development
- SQLite for simple local development
- Gunicorn with Uvicorn worker for ASGI serving
- python-dotenv for environment configuration
- Black for formatting, Ruff for linting, and project-wide production mypy checks
- Playwright Chromium for admin visual regression testing

## Project Structure

```text
.
├── apps/
│   ├── accounts/
│   ├── catalog/
│   ├── core/
│   └── orders/
├── docs/
│   └── features/
├── docker/
├── nginx/
├── tests/
│   ├── browser/
│   └── integration/
├── locale/
│   └── ar/
├── project/
│   ├── settings/
│   ├── asgi.py
│   ├── urls.py
│   └── exception_handler.py
├── requirements/
├── Dockerfile
├── docker-compose.yaml
├── manage.py
└── .env.example
```

## Important Files

- `project/settings/__init__.py` selects the settings module using `ENV`.
- `project/settings/local.py` contains the shared base/local settings.
- `project/settings/deployed.py` provides the shared fail-fast staging and production security baseline.
- `project/settings/production.py` enables the production HSTS duration.
- `project/asgi.py` is the sole application server entry point.
- `apps/core/management/commands/startapp.py` overrides Django's `startapp` command to support nested app paths and auto-register apps.
- `apps/core/management/commands/seed_catalog.py` creates repeatable bilingual development data and a catalog of real beauty products from `apps/core/seed/catalog.json` (data and photos from Open Beauty Facts).
- `locale/` contains committed translation source files.
- `docker-compose.yaml` runs Nginx, Django, PostgreSQL, volume initialization,
  and the optional Mailpit profile.
- `.env.example` documents the environment variables needed to run the project.
- `requirements/base.lock` pins and hashes the complete production dependency tree.

## Verification And Deployment

Pull requests verify Django checks, pending migrations, translations, the full
PostgreSQL test suite, the production settings baseline, the dependency lock
and audit, Black formatting, Ruff linting, production-code mypy checks, ShellCheck,
the admin login visual baseline, container volume initialization, and Nginx
health.

Pushes to `dev`, `stage`, and `master` run the deployment workflow after the
application quality gate. Manual deployments use the immutable revision
recorded by the quality job, not a fresh checkout of a moving branch. Development uses Mailpit. Staging and production require a
configured HTTPS OTP webhook or real SMTP service; see
[Settings Environments](docs/features/settings/README.md).

## Notes

- `.env` variants and private key files are ignored by Git. Commit
  `.env.example`, not environment-specific secret files.
- `.po` translation files are committed; generated `.mo` files are ignored.
- `.venv/`, `__pycache__/`, `staticfiles/`, `media/`, and SQLite database files are ignored.
- The default Docker workflow is Postgres.
- The recommended non-Docker local workflow is SQLite.
