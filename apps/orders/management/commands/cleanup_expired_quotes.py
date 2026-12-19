from typing import Any

from django.core.management.base import BaseCommand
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
        queryset.delete()
        self.stdout.write(f"Deleted {count} expired checkout quote(s).")
