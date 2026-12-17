from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("order", "0002_checkoutquote_discount_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="checkoutquote",
            name="address_snapshot",
            field=models.JSONField(default=dict),
        ),
    ]
