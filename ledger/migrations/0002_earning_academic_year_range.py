from django.core.validators import RegexValidator
from django.db import migrations, models
from django.db.models.functions import Cast, Concat, Right, Substr


def add_year_suffix(apps, schema_editor):
    earning = apps.get_model("ledger", "Earning")
    next_year = Cast("academic_year", models.IntegerField()) + 1
    suffix = Right(Cast(next_year, models.CharField()), 2)
    earning.objects.using(schema_editor.connection.alias).update(
        academic_year=Concat("academic_year", models.Value("/"), suffix)
    )
    if schema_editor.connection.vendor == "postgresql":
        # Flush deferred foreign-key checks before altering the table again.
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


def restore_start_year(apps, schema_editor):
    earning = apps.get_model("ledger", "Earning")
    earning.objects.using(schema_editor.connection.alias).update(academic_year=Substr("academic_year", 1, 4))
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [("ledger", "0001_initial")]

    operations = [
        migrations.RemoveConstraint(model_name="earning", name="ledger_earning_valid_semester"),
        migrations.AlterField(
            model_name="earning",
            name="academic_year",
            field=models.CharField(
                max_length=7,
                validators=[
                    RegexValidator(
                        r"^(19[0-9]{2}|[2-9][0-9]{3})/[0-9]{2}$",
                        "Enter an academic year as YYYY/YY, such as 2082/83 or 2025/26.",
                    )
                ],
            ),
        ),
        migrations.RunPython(add_year_suffix, restore_start_year),
        migrations.AddConstraint(
            model_name="earning",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    academic_year__regex=r"^(19[0-9]{2}|[2-9][0-9]{3})/[0-9]{2}$", semester__range=(1, 8)
                ),
                name="ledger_earning_valid_term",
            ),
        ),
    ]
