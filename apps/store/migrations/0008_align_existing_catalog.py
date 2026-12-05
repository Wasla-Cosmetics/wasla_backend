from django.db import migrations, models


def publish_existing_products(apps, schema_editor):
    Product = apps.get_model("store", "Product")
    for product in Product.objects.all().iterator():
        if not product.sku:
            product.sku = f"WASLA-{product.pk:08d}"
        product.is_published = True
        product.save(update_fields=["sku", "is_published"])


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0007_enforce_product_price_and_review_rating"),
    ]

    operations = [
        migrations.AddField(
            model_name="ad",
            name="destination_url",
            field=models.URLField(blank=True, verbose_name="destination URL"),
        ),
        migrations.AddField(
            model_name="ad",
            name="ends_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="ends at"),
        ),
        migrations.AddField(
            model_name="ad",
            name="is_active",
            field=models.BooleanField(default=True, verbose_name="active"),
        ),
        migrations.AddField(
            model_name="ad",
            name="starts_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="starts at"),
        ),
        migrations.AddField(
            model_name="brand",
            name="is_active",
            field=models.BooleanField(default=True, verbose_name="active"),
        ),
        migrations.AddField(
            model_name="category",
            name="is_active",
            field=models.BooleanField(default=True, verbose_name="active"),
        ),
        migrations.AddField(
            model_name="product",
            name="barcode",
            field=models.CharField(
                blank=True,
                db_index=True,
                max_length=64,
                null=True,
                verbose_name="barcode",
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="is_published",
            field=models.BooleanField(default=False, verbose_name="published"),
        ),
        migrations.AddField(
            model_name="product",
            name="sku",
            field=models.CharField(
                blank=True,
                max_length=64,
                null=True,
                unique=True,
                verbose_name="SKU",
            ),
        ),
        migrations.RunPython(publish_existing_products, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="product",
            name="reward_points",
        ),
    ]
