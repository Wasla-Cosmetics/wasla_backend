import django.db.models.deletion
from django.db import migrations, models


def assign_product_store(apps, schema_editor):
    Product = apps.get_model("catalog", "Product")
    Category = apps.get_model("catalog", "Category")
    Store = apps.get_model("catalog", "Store")
    through = Category.stores.through
    fallback_store_id = (
        Store.objects.order_by("pk").values_list("pk", flat=True).first()
    )
    for product in Product.objects.all().iterator():
        store_id = (
            through.objects.filter(category_id=product.category_id)
            .order_by("store_id")
            .values_list("store_id", flat=True)
            .first()
        )
        if store_id is None:
            store_id = fallback_store_id
        if store_id is None:
            raise RuntimeError(
                f"Cannot assign a store to product {product.pk}: no stores exist."
            )
        product.store_id = store_id
        product.save(update_fields=["store_id"])


def restore_category_stores(apps, schema_editor):
    Product = apps.get_model("catalog", "Product")
    Category = apps.get_model("catalog", "Category")
    through = Category.stores.through
    for product in Product.objects.all().iterator():
        if product.store_id is None:
            continue
        through.objects.get_or_create(
            category_id=product.category_id,
            store_id=product.store_id,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0003_category_stores"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="store",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="products",
                to="catalog.store",
                verbose_name="store",
            ),
        ),
        migrations.RunPython(assign_product_store, restore_category_stores),
        migrations.AlterField(
            model_name="product",
            name="store",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="products",
                to="catalog.store",
                verbose_name="store",
            ),
        ),
        migrations.RemoveField(
            model_name="category",
            name="stores",
        ),
    ]
