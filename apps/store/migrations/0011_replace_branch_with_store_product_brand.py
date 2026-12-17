import django.db.models.deletion
from django.db import migrations, models


def backfill_product_brand(apps, schema_editor):
    Product = apps.get_model("store", "Product")
    for product in Product.objects.select_related("category__store").iterator():
        product.brand_id = product.category.store.brand_id
        product.save(update_fields=["brand"])


def restore_store_brand(apps, schema_editor):
    Brand = apps.get_model("store", "Brand")
    Product = apps.get_model("store", "Product")
    Store = apps.get_model("store", "Store")

    fallback_brand = Brand.objects.order_by("pk").first()
    for store in Store.objects.all().iterator():
        product = (
            Product.objects.filter(category__store=store)
            .select_related("brand")
            .order_by("pk")
            .first()
        )
        brand_id = product.brand_id if product else None
        if brand_id is None and fallback_brand is not None:
            brand_id = fallback_brand.pk
        if brand_id is not None:
            Store.objects.filter(pk=store.pk).update(brand_id=brand_id)


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0010_product_reserved_quantity_and_more"),
    ]

    operations = [
        migrations.RenameModel(
            old_name="Branch",
            new_name="Store",
        ),
        migrations.RenameField(
            model_name="category",
            old_name="branch",
            new_name="store",
        ),
        migrations.AlterField(
            model_name="category",
            name="store",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="categories",
                to="store.store",
                verbose_name="store",
            ),
        ),
        migrations.AlterModelOptions(
            name="store",
            options={
                "ordering": ["title"],
                "verbose_name": "store",
                "verbose_name_plural": "stores",
            },
        ),
        migrations.AlterField(
            model_name="store",
            name="image",
            field=models.ImageField(
                blank=True,
                default="default.jpeg",
                upload_to="stores/",
                verbose_name="image",
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="brand",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="products",
                to="store.brand",
                verbose_name="brand",
            ),
        ),
        migrations.RunPython(
            backfill_product_brand,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="product",
            name="brand",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="products",
                to="store.brand",
                verbose_name="brand",
            ),
        ),
        migrations.AlterField(
            model_name="store",
            name="brand",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="branches",
                to="store.brand",
                verbose_name="brand",
            ),
        ),
        migrations.RunPython(
            migrations.RunPython.noop,
            restore_store_brand,
        ),
        migrations.RemoveField(
            model_name="store",
            name="brand",
        ),
    ]
