# Development Commands

Common commands for day-to-day development.

## Django Checks

```bash
python manage.py check
```

## Migrations

Create migrations:

```bash
python manage.py makemigrations
```

Apply migrations:

```bash
python manage.py migrate
```

Check that model changes have migrations:

```bash
python manage.py makemigrations --check --dry-run
```

Never edit an applied migration to represent a new model change. Add a new
migration and verify both forward and reverse behavior when the data change is
non-trivial.

## Tests

Run the full Django suite:

```bash
python manage.py test
```

Run one app or test module while iterating:

```bash
python manage.py test apps.catalog
python manage.py test apps.catalog.test_search
```

The CI suite uses PostgreSQL. SQLite is convenient locally, but changes to
queries, constraints, migrations, or transaction handling should also be
verified against PostgreSQL through Docker or the pull-request pipeline.

Run the container integration checks directly:

```bash
tests/integration/test_volume_initialization.sh
tests/integration/test_nginx_healthcheck.sh
```

## Dependencies

Regenerate the production dependency lock after changing `requirements/base.txt`:

```bash
pip-compile --no-header --no-annotate --strip-extras --generate-hashes --resolver=backtracking --output-file=requirements/base.lock requirements/base.txt
```

Audit the locked production dependencies (same command as CI):

```bash
python scripts/audit_dependencies.py
```

Temporary exception: [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
affects Pillow 13.0.0's ImageMath integer division/modulo operations, which
Wasla does not use. A fixed PyPI release is not yet available. The audit
ignores only this advisory for the exact pin `pillow==13.0.0` until
2027-01-09 UTC, when the exception automatically expires. Review the advisory
before that date, upgrade to the patched release as soon as it becomes
available, regenerate the lock, and remove the exception. All other
findings still fail CI.

To run a strict audit including the temporarily excepted advisory:

```bash
pip-audit --require-hashes -r requirements/base.lock
```

`requirements/base.txt` is the human-maintained production input.
`requirements/base.lock` is the generated, hashed deployment lock and must be
committed whenever the input changes.

## Formatting

Format the project:

```bash
python -m black project apps
```

Check formatting:

```bash
python -m black --check project apps
```

## Linting And Type Checks

Run the configured Ruff rules and production-code mypy target:

```bash
ruff check .
mypy
```

The mypy target covers all Python production modules under `apps/` and
`project/`, plus `manage.py`, and rejects untyped or partially typed function
definitions. Tests and generated migrations remain outside this gate. External
packages without typing metadata have narrowly scoped import overrides; do not
suppress entire application modules to make the gate pass.

Validate shell scripts with ShellCheck when it is installed:

```bash
shellcheck docker/*.sh tests/integration/*.sh
```

## Browser Visual Regression

Install the pinned Playwright browser once, then compare the admin login page
with its committed baseline:

```bash
python -m playwright install chromium
RUN_BROWSER_TESTS=1 python manage.py test tests.browser
```

When an intentional visual change has been reviewed, update and immediately
verify the baseline:

```bash
RUN_BROWSER_TESTS=1 UPDATE_VISUAL_BASELINES=1 python manage.py test tests.browser
RUN_BROWSER_TESTS=1 python manage.py test tests.browser
```

Unexpected screenshots and pixel-difference images are written to
`/tmp/wasla-visual-regressions/`. CI uploads that directory on failure.

## Local Server

```bash
python manage.py runserver
```

## Seed Data

Create or refresh bilingual development data and the demo catalog:

```bash
python manage.py seed_catalog
```

The command is idempotent and seeds 144 real beauty products from 31 brands
(CeraVe, La Roche-Posay, Garnier, NIVEA, Maybelline, and others), one store,
5 top-level categories with 16 subcategories, 5 ads, 3 demo users, a guest
user, and demo product reviews:

| Category    | Subcategories                                                        |
| ----------- | -------------------------------------------------------------------- |
| Skin Care   | Cleansers & Micellar Water, Moisturizers, Serums & Treatments, Sunscreen |
| Hair Care   | Shampoo, Conditioners & Masks, Hair Oils & Styling                   |
| Body Care   | Body Lotions & Creams, Shower & Soap, Deodorants, Hand & Lip Care    |
| Makeup      | Face Makeup, Eye Makeup, Lip Makeup                                  |
| Baby Care   | Baby Bath & Shampoo, Baby Skin Care                                  |

The catalog data lives in `apps/core/seed/catalog.json`. Product names,
brands, barcodes and photos come from
[Open Beauty Facts](https://world.openbeautyfacts.org) (data under the
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), photos under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)). Arabic
titles, descriptions and EGP prices were written for this catalog, and prices
are approximate.

Product photos are downloaded on the first run (internet access required),
resized, and stored under `media/seed_catalog/`; later runs reuse them. Photos
that cannot be downloaded fall back to `default.jpeg`, and running the command
again retries them. Pass `--no-images` to skip downloading entirely.

The command preserves the `Store → Product`, `Category → Product`, and
`Brand → Product` relationships. Existing products retain their prices and
stock; missing or legacy images may be replaced. The seed store, brands, and
categories are made visible, and the designated demo users are refreshed
(including profile, permissions, activation state, and password). It refuses
to run when `ENV` is staging or production. Run it only against isolated
development data, not an environment containing real customer accounts.

If your database still has the previous generated catalog (500 `WASLA-DEMO-`
products), remove it while seeding:

```bash
python manage.py seed_catalog --replace-demo
```

This deletes the old demo products (except any already used in orders), the
old `Demo:` ads, and old brands and categories that are left empty.

The default demo accounts are:

```text
Admin:     +201000000001
Customer:  +201000000002
Customer:  +201000000003
Password:  WaslaDemo123!
```

Set another password for all seeded accounts with:

```bash
python manage.py seed_catalog --password "AnotherStrongPassword123!"
```

Custom passwords are never printed to command output.

Operational cache rows and third-party token/session tables are intentionally
not seeded.

## Docker Stack

```bash
docker compose up -d --build
docker compose logs -f django
docker compose down
```

Run Django commands in the active stack with:

```bash
docker compose exec django python manage.py check
docker compose exec django python manage.py test
```

## Pull-Request Quality Gate

Before opening a pull request, run at least:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py compilemessages --ignore ".venv/*" --verbosity 0
python manage.py test
python -m black --check .
ruff check .
mypy
shellcheck docker/*.sh tests/integration/*.sh
```

CI additionally verifies production settings, the dependency lock and audit,
PostgreSQL behavior, browser visual output, writable container volumes, and the
Nginx healthcheck.
