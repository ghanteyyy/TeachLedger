from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ledger", "0002_earning_academic_year_range")]

    operations = [
        migrations.AlterModelOptions(name="earning", options={"ordering": ["-pk"]}),
        migrations.AlterField(
            model_name="earning",
            name="taught_on",
            field=models.DateField(editable=False, null=True),
        ),
    ]
