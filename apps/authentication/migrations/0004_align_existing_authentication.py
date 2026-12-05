import re

from django.db import migrations, models


def normalize_existing_phone_numbers(apps, schema_editor):
    User = apps.get_model("authentication", "User")
    normalized_phones: set[str] = set()
    for user in User.objects.order_by("pk").iterator():
        normalized = re.sub(r"[\s()-]", "", user.phone.strip())
        if normalized.startswith("00"):
            normalized = f"+{normalized[2:]}"
        if normalized in normalized_phones:
            raise RuntimeError("Phone normalization would create duplicate users.")
        normalized_phones.add(normalized)
        if normalized != user.phone:
            user.phone = normalized
            user.save(update_fields=["phone"])


class Migration(migrations.Migration):
    dependencies = [
        ("authentication", "0003_guestuser_expires_at"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="user",
            name="reward_points",
        ),
        migrations.AddField(
            model_name="user",
            name="otp_attempts",
            field=models.PositiveSmallIntegerField(
                default=0, verbose_name="otp attempts"
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="otp_last_sent_at",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="otp last sent at"
            ),
        ),
        migrations.RunPython(
            normalize_existing_phone_numbers,
            migrations.RunPython.noop,
        ),
    ]
