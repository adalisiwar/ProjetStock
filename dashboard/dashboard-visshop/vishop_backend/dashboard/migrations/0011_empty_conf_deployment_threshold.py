from django.db import migrations, models


def raise_old_default_empty_confidence(apps, schema_editor):
    # 0.1 was the previous default; at that threshold the RF-DETR model draws
    # low-confidence fragments. Custom values set by an operator are kept.
    SiteConfig = apps.get_model("dashboard", "SiteConfig")
    SiteConfig.objects.filter(empty_conf=0.1).update(empty_conf=0.5)


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0010_shelflayout_aisle_name"),
    ]

    operations = [
        migrations.RunPython(
            raise_old_default_empty_confidence,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="siteconfig",
            name="empty_conf",
            field=models.FloatField(default=0.5),
        ),
    ]
