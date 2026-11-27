from django.conf import settings


def ledger(request):
    return {"currency": settings.LEDGER_CURRENCY}

