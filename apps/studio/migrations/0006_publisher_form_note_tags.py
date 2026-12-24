from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("studio", "0005_step_schemas_and_publisher_tone"),
    ]

    operations = [
        migrations.AddField(
            model_name="publisherformnote",
            name="tags",
            field=models.TextField(
                blank=True,
                help_text="Comma-separated tags that every post should include, such as ethiopia, news.",
            ),
        ),
    ]
