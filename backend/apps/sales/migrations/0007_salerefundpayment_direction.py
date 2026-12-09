from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sales", "0006_sale_offline_authorization"),
    ]

    operations = [
        migrations.AddField(
            model_name="salerefundpayment",
            name="direction",
            field=models.CharField(
                choices=[
                    ("REFUND", "Refund to customer"),
                    ("COLLECT", "Collect from customer"),
                ],
                default="REFUND",
                max_length=10,
            ),
        ),
    ]
