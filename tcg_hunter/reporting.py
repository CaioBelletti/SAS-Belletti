import csv
from datetime import timedelta

from django.db.models import Min
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone


def csv_download(filename):
    response = HttpResponse(content_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
    })
    response.write("\ufeff")
    return response, csv.writer(response)


def sheet_text(value):
    # Excel and compatible viewers interpret these prefixes as formulas.
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def price_series(records):
    now = timezone.now()
    recent = records.filter(available=True, observed_at__range=(now - timedelta(days=30), now))
    latest = recent.first()
    if not latest:
        return None
    aggregates = recent.filter(source=latest.source, currency=latest.currency, basis=latest.basis).order_by().annotate(
        day=TruncDate("observed_at"),
    ).values("day").annotate(value=Min("value")).order_by("-day")[:14]
    rows = list(reversed(aggregates))
    top = max(row["value"] for row in rows)
    return {
        "source": latest.get_source_display(), "currency": latest.currency, "basis": latest.get_basis_display(),
        "rows": rows, "max": top,
    }
