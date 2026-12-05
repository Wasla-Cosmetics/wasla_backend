from django.db import migrations, models


def publish_existing_branches(apps, schema_editor):
    Branch = apps.get_model("store", "Branch")
    Branch.objects.update(is_published=True)


class Migration(migrations.Migration):
    dependencies = [
        ("store", "0008_align_existing_catalog"),
    ]

    operations = [
        migrations.RenameField(
            model_name="ad",
            old_name="is_active",
            new_name="is_published",
        ),
        migrations.RenameField(
            model_name="ad",
            old_name="starts_at",
            new_name="published_at",
        ),
        migrations.RenameField(
            model_name="ad",
            old_name="ends_at",
            new_name="unpublished_at",
        ),
        migrations.RenameField(
            model_name="brand",
            old_name="is_active",
            new_name="is_published",
        ),
        migrations.RenameField(
            model_name="category",
            old_name="is_active",
            new_name="is_published",
        ),
        migrations.AddField(
            model_name="branch",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=False,
                verbose_name="published",
            ),
        ),
        migrations.AddField(
            model_name="branch",
            name="published_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="published at",
            ),
        ),
        migrations.AddField(
            model_name="branch",
            name="unpublished_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="unpublished at",
            ),
        ),
        migrations.RunPython(
            publish_existing_branches,
            migrations.RunPython.noop,
        ),
        migrations.AddField(
            model_name="brand",
            name="published_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="published at",
            ),
        ),
        migrations.AddField(
            model_name="brand",
            name="unpublished_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="unpublished at",
            ),
        ),
        migrations.AddField(
            model_name="category",
            name="published_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="published at",
            ),
        ),
        migrations.AddField(
            model_name="category",
            name="unpublished_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="unpublished at",
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="published_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="published at",
            ),
        ),
        migrations.AddField(
            model_name="product",
            name="unpublished_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="unpublished at",
            ),
        ),
        migrations.AlterField(
            model_name="ad",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=False,
                verbose_name="published",
            ),
        ),
        migrations.AlterField(
            model_name="ad",
            name="published_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="published at",
            ),
        ),
        migrations.AlterField(
            model_name="ad",
            name="unpublished_at",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="unpublished at",
            ),
        ),
        migrations.AlterField(
            model_name="brand",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=False,
                verbose_name="published",
            ),
        ),
        migrations.AlterField(
            model_name="category",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=False,
                verbose_name="published",
            ),
        ),
        migrations.AlterField(
            model_name="product",
            name="is_published",
            field=models.BooleanField(
                db_index=True,
                default=False,
                verbose_name="published",
            ),
        ),
    ]
