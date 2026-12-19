from django.db import migrations, models


def lower_existing_default_shelf_confidence(apps, schema_editor):
    SiteConfig = apps.get_model("dashboard", "SiteConfig")
    SiteConfig.objects.filter(shelf_conf=0.25).update(shelf_conf=0.1)


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0006_siteconfig_manager_id_siteconfig_n8n_webhook_url_and_more"),
    ]

    operations = [
        migrations.RunPython(
            lower_existing_default_shelf_confidence,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="siteconfig",
            name="shelf_conf",
            field=models.FloatField(default=0.1),
        ),
    ]
