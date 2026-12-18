from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0027_email_delivery"),
    ]

    operations = [
        migrations.AlterField(
            model_name="emailcode",
            name="purpose",
            field=models.CharField(
                choices=[("signup", "Sign up"), ("signin", "Sign in"),
                         ("password", "Make a password")],
                max_length=10),
        ),
    ]
