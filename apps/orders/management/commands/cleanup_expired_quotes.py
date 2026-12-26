from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.orders.models import CheckoutQuote


class Command(BaseCommand):
    help = "Delete expired checkout quotes that were not converted into orders."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report expired quotes without deleting them.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        queryset = CheckoutQuote.objects.filter(
            expires_at__lte=timezone.now(), order__isnull=True
        )
        count = queryset.count()
        if options.get("dry_run"):
            self.stdout.write(f"{count} expired checkout quote(s) would be deleted.")
            return
        deleted = 0
        for quote_id in queryset.values_list("pk", flat=True).iterator():
            with transaction.atomic():
                quote = (
                    CheckoutQuote.objects.select_for_update()
                    .filter(pk=quote_id)
                    .first()
                )
                if (
                    quote
                    and quote.expires_at <= timezone.now()
                    and not hasattr(quote, "order")
                ):
                    quote.delete()
                    deleted += 1
        self.stdout.write(f"Deleted {deleted} expired checkout quote(s).")
