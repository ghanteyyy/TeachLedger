from decimal import Decimal

from django.db.models import DecimalField, F, Max, Q, Sum

from .models import Earning


SUMMARY_FIELDS = ("college_id", "college__name", "semester", "subject_id", "subject__name")


def semester_earnings(entries):
    return entries.order_by().values(*SUMMARY_FIELDS).annotate(
        amount=Sum(F("periods") * F("period_rate"), output_field=DecimalField()),
        periods=Sum("periods", filter=Q(basis=Earning.Basis.PERIOD), default=0),
    ).order_by("college__name", "semester", "subject__name")


def unpaid_earnings(summaries, payment_entries):
    balances = {
        (row["college_id"], row["semester"], row["subject_id"]): dict(row, payment_revision=0)
        for row in summaries
    }
    paid = payment_entries.order_by().values(*SUMMARY_FIELDS).annotate(
        amount=Sum("amount"), periods=Sum("periods"), payment_revision=Max("pk"),
    )
    for row in paid:
        key = row["college_id"], row["semester"], row["subject_id"]
        balance = balances.setdefault(key, dict(row, amount=Decimal("0"), periods=0))
        balance["amount"] -= row["amount"]
        balance["periods"] -= row["periods"]
        balance["payment_revision"] = row["payment_revision"]

    return sorted(balances.values(), key=lambda row: (
        row["college__name"].casefold(), row["semester"], (row["subject__name"] or "").casefold(),
    ))
