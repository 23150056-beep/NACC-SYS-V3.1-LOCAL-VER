import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0025_isa_recovery_use"),
    ]

    operations = [
        migrations.CreateModel(
            name="WeeklyDigestSent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name="ID")),
                ("week", models.CharField(max_length=8)),
                ("kind", models.CharField(max_length=40)),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("user", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="weekly_digests_sent", to=settings.AUTH_USER_MODEL)),
            ],
            options={"db_table": "tbl_weekly_digest_sent"},
        ),
        migrations.AddConstraint(
            model_name="weeklydigestsent",
            constraint=models.UniqueConstraint(
                fields=("user", "week", "kind"), name="uniq_weekly_digest_per_week"),
        ),
    ]
