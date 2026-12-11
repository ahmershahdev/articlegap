import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("gaps", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="GapItemCategory",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("key", models.CharField(db_index=True, max_length=512)),
            ],
        ),
        migrations.AddField(
            model_name="gapitem",
            name="length_bytes",
            field=models.PositiveIntegerField(null=True),
        ),
        migrations.AddField(
            model_name="gapitem",
            name="metadata_checked",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="gaprun",
            name="phase",
            field=models.CharField(
                choices=[
                    ("discovery", "Finding gaps"),
                    ("metadata", "Loading article metadata"),
                    ("pageviews", "Checking pageviews"),
                    ("ranking", "Ranking gaps"),
                ],
                default="discovery",
                max_length=12,
            ),
        ),
        migrations.AddIndex(
            model_name="gapitem",
            index=models.Index(
                fields=["run", "metadata_checked"], name="gaps_gapite_run_id_fe714d_idx"
            ),
        ),
        migrations.AddField(
            model_name="gapitemcategory",
            name="item",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="categories",
                to="gaps.gapitem",
            ),
        ),
        migrations.AddConstraint(
            model_name="gapitemcategory",
            constraint=models.UniqueConstraint(
                fields=("item", "key"), name="gap_item_unique_category"
            ),
        ),
    ]
