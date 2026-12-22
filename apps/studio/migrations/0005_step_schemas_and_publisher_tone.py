from django.db import migrations, models


def seed_reaction_tone(apps, schema_editor):
    PublisherFormNote = apps.get_model("studio", "PublisherFormNote")
    defaults = {
        "telegram": {
            "reaction": "Keep the source reaction. Do not invent hype or first-person claims.",
            "tone": "Direct channel voice. Short paragraphs.",
        },
        "x": {
            "reaction": "Keep the source reaction. No hashtag stuffing.",
            "tone": "Plain, compact, and specific.",
        },
        "linkedin": {
            "reaction": "Keep the source reaction. Stay professional.",
            "tone": "Clear professional report. No slang.",
        },
    }
    for plugin_type, values in defaults.items():
        PublisherFormNote.objects.filter(plugin_type=plugin_type).update(**values)


class Migration(migrations.Migration):

    dependencies = [
        ("studio", "0004_variant_status_and_assets"),
    ]

    operations = [
        migrations.AddField(
            model_name="publisherformnote",
            name="reaction",
            field=models.TextField(
                blank=True,
                help_text="Reaction cues the draft may use for this publisher.",
            ),
        ),
        migrations.AddField(
            model_name="publisherformnote",
            name="tone",
            field=models.TextField(
                blank=True,
                help_text="Tone guidance for this publisher.",
            ),
        ),
        migrations.AlterField(
            model_name="publisherformnote",
            name="note",
            field=models.TextField(
                help_text="Platform format rules used in step 3, such as HTML allowed or plain text only."
            ),
        ),
        migrations.AlterField(
            model_name="draftvariant",
            name="asset_kind",
            field=models.CharField(
                choices=[
                    ("none", "None"),
                    ("link", "Link"),
                    ("image", "Image"),
                    ("video", "Video"),
                    ("forward_or_repost", "Forward or repost"),
                ],
                default="none",
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="draftvariant",
            name="asset_url",
            field=models.CharField(blank=True, max_length=1000),
        ),
        migrations.RunPython(seed_reaction_tone, migrations.RunPython.noop),
    ]
