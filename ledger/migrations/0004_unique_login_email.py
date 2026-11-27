from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    dependencies = [("ledger", "0003_hide_earning_teaching_date")]

    operations = [
        migrations.AddConstraint(
            model_name="customuser",
            constraint=models.UniqueConstraint(
                Lower("email"), condition=~models.Q(email=""), name="ledger_user_login_email_unique"
            ),
        ),
    ]
