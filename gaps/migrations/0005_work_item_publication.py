from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("gaps", "0004_work_item_claims"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="workitem",
            name="publication_detected_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="workitem",
            name="published_title",
            field=models.TextField(blank=True),
        ),
        migrations.AddConstraint(
            model_name="workitem",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("publication_detected_at__isnull", True),
                        ("published_title", ""),
                    ),
                    models.Q(
                        ("publication_detected_at__isnull", False),
                        models.Q(("published_title", ""), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="work_item_publication_details",
            ),
        ),
    ]
