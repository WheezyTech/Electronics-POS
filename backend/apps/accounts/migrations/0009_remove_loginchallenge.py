from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0008_loginratelimit_device_proof_nonce_cleanup_at_and_more"),
    ]

    operations = [
        migrations.DeleteModel(
            name="LoginChallenge",
        ),
    ]
