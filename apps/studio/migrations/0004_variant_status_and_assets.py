from django.db import migrations, models
import django.db.models.deletion


def copy_bundle_status_to_variants(apps, schema_editor):
    DraftBundle = apps.get_model("studio", "DraftBundle")
    DraftVariant = apps.get_model("studio", "DraftVariant")
    for bundle in DraftBundle.objects.all():
        if bundle.status == "REJECTED":
            DraftVariant.objects.filter(bundle=bundle, status="PENDING").update(status="REJECTED")


class Migration(migrations.Migration):

    dependencies = [
        ("ingestion", "0002_rawcontentgroup_rawcontentitem_group"),
        ("studio", "0003_prompt_notes"),
    ]

    operations = [
        migrations.AddField(
            model_name="draftbundle",
            name="selected_item",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="selected_bundles",
                to="ingestion.rawcontentitem",
            ),
        ),
        migrations.AddField(
            model_name="draftvariant",
            name="asset_kind",
            field=models.CharField(
                choices=[
                    ("none", "None"),
                    ("link", "Link"),
                    ("image", "Image"),
                    ("video", "Video"),
                ],
                default="none",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="draftvariant",
            name="asset_query",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="draftvariant",
            name="asset_title",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name="draftvariant",
            name="asset_url",
            field=models.URLField(blank=True, max_length=1000),
        ),
        migrations.AlterField(
            model_name="draftvariant",
            name="status",
            field=models.CharField(
                choices=[
                    ("PENDING", "Pending"),
                    ("REJECTED", "Rejected"),
                    ("QUEUED", "Queued"),
                    ("PUBLISHED", "Published"),
                    ("FAILED", "Failed"),
                ],
                default="PENDING",
                max_length=16,
            ),
        ),
        migrations.RunPython(copy_bundle_status_to_variants, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="draftbundle",
            name="status",
        ),
    ]
