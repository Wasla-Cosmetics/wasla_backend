# Audit Logging

Wasla domain models opt into auditing through `AuditLogMixin`. The shared
`TimeStampedModel` and `PublishableModel` bases already include the marker, and
standalone domain models add it directly.

The central signal handlers record:

- create, update, and delete actions;
- the target model label, content type, and object ID;
- a JSON snapshot of concrete model fields;
- field-level before/after values for updates;
- the authenticated user when the action happens during an HTTP request; and
- the time of the action.

Audit rows use a generic content-type relationship because they intentionally
refer to many unrelated model types. The model label, object ID, display value,
and snapshot remain available after the target object is deleted. Audit rows are
immutable in Django admin.

Fields whose names contain `password`, `secret`, `token`, `otp`, or
`session_key` are stored as `[REDACTED]`. The audit model itself, operational
cache tables, guest sessions, and cart working tables (`Cart`, `CartItem`,
`CartOperation`) are not audited, preventing recursion and high-volume
technical noise.

## Write-path requirement

Audited application code must use model `save()`, model `delete()`, or queryset
`delete()`. Django does not emit model save signals for `bulk_create()`,
`bulk_update()`, or `QuerySet.update()`, and raw SQL is outside the model layer.
Wasla's business write paths avoid those operations for audited models. If
future code requires absolute coverage for arbitrary SQL, use database triggers
instead of extending this application-level mixin.

Audit writes participate in the enclosing database transaction of business
workflows such as checkout, fulfillment, and password changes. Direct model
writes in autocommit mode are not an independent guarantee of atomic audit
logging; wrap business operations in `transaction.atomic()` when the audit
record must commit or roll back with the write. Restrict `core.view_auditlog`
to trusted staff because snapshots contain operational and customer data.
