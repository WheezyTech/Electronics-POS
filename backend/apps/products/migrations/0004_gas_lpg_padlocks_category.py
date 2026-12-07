from django.db import migrations


def add_gas_lpg_padlocks_category(apps, schema_editor):
    category = apps.get_model("products", "Category")
    category.objects.get_or_create(
        name="Gas/LPG Padlocks",
        defaults={
            "description": "Dedicated stock for Gas and LPG padlocks.",
            "is_active": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("products", "0003_add_gas_and_lpg_catalog"),
    ]

    operations = [
        migrations.RunPython(
            add_gas_lpg_padlocks_category,
            migrations.RunPython.noop,
        ),
    ]
