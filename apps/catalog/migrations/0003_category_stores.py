from django.db import migrations, models


def copy_store_to_stores(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    through = Category.stores.through
    through.objects.bulk_create(
        [
            through(category_id=category.pk, store_id=category.store_id)
            for category in Category.objects.exclude(store_id__isnull=True).only(
                "pk", "store_id"
            )
        ],
        ignore_conflicts=True,
    )


def copy_stores_to_store(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    for category in Category.objects.all():
        store_id = (
            category.stores.order_by("pk").values_list("store_id", flat=True).first()
        )
        if store_id is not None:
            category.store_id = store_id
            category.save(update_fields=["store_id"])


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0002_wishlistitem_alter_ad_options_ad_placement_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="category",
            name="stores",
            field=models.ManyToManyField(
                related_name="categories",
                to="catalog.store",
                verbose_name="stores",
            ),
        ),
        migrations.RunPython(copy_store_to_stores, copy_stores_to_store),
        migrations.RemoveField(
            model_name="category",
            name="store",
        ),
    ]
