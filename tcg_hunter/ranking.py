from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal

from django.db import connection, transaction
from django.db.models import F, Window
from django.db.models.functions import RowNumber
from django.utils import timezone

from .calculation import Inputs, Scenario, calculate, money
from .models import Alert, Currency, FxRate, Item, Quote

REFERENCE_AGE = timedelta(days=5)
OFFER_AGE = timedelta(hours=48)
FX_AGE = timedelta(days=7)


def latest_by_reference(query):
    return query.annotate(
        latest=Window(
            expression=RowNumber(),
            partition_by=[F("item_id"), F("source"), F("reference")],
            order_by=[F("observed_at").desc(), F("pk").desc()],
        )
    ).filter(latest=1)


def current_fx(now=None):
    now = now or timezone.now()
    quotes = {}
    rows = FxRate.objects.filter(quoted_at__range=(now - FX_AGE, now)).order_by("currency", "-quoted_at")
    for row in rows:
        quotes.setdefault(row.currency, row)
    return {Currency.BRL: Decimal(1), **{currency: row.rate for currency, row in quotes.items()}}


def comparison(item, buy, sale, rates):
    route = item.route
    rate = rates[buy.currency]
    route_fx = rates[route.currency]
    domestic = route.cardkingdom_domestic if buy.source == Quote.Source.CARD_KINGDOM else buy.domestic_shipping
    values = Inputs(
        buy.value, rate, sale.value, money(domestic * rate),
        money(route.international_shipping * route_fx), money(route.insurance * route_fx),
        money(route.service_fee * route_fx), route.other_cost_brl, route.fx_fee, route.duty, route.icms,
        route.sale_fee, route.sale_expenses_brl, item.target_margin, item.minimum_profit,
    )
    return calculate(values), calculate(replace(values, duty_pct=Decimal(0), icms_pct=route.immunity_icms))


@dataclass(frozen=True)
class Result:
    item: Item
    sale: Quote | None
    foreign: Quote | None
    buy: Quote | None = None
    regular: Scenario | None = None
    immunity: Scenario | None = None
    eligible: bool = False
    reason: str = ""


def assess(item, quotes, rates, now):
    offers_at = now - OFFER_AGE
    valid = [q for q in quotes if q.available and q.observed_at <= now]
    domestic = [q for q in valid if q.source == Quote.Source.LIGA]
    sale = min(
        (q for q in domestic if q.basis == Quote.Basis.OFFER and q.observed_at >= offers_at),
        default=None, key=lambda q: q.value,
    )
    reference = next((q for q in domestic if q.observed_at >= now - REFERENCE_AGE), None)
    references = [q for q in valid if q.source != Quote.Source.LIGA and q.observed_at >= now - REFERENCE_AGE]
    foreign = next((q for q in references if q.basis == Quote.Basis.OFFER and q.observed_at >= offers_at), None)
    if foreign is None:
        foreign = next((q for q in references if q.basis == Quote.Basis.REFERENCE), None)
    if not sale:
        return Result(item, reference, foreign, reason="Oferta equivalente na LigaMagic pendente")
    if not item.route or item.route.valid_until < timezone.localdate(now):
        return Result(item, sale, foreign, reason="Perfil logístico com orçamento válido pendente")
    candidates = [
        q for q in references if q.basis == Quote.Basis.OFFER and q.observed_at >= offers_at
        and (
            q.source == Quote.Source.INTERNATIONAL
            or q.source == Quote.Source.CARD_KINGDOM and item.route.provider == item.route.Provider.US_CLOSER
            and item.route.cardkingdom_domestic is not None
        )
    ]
    if not candidates:
        return Result(item, sale, foreign, reason="Oferta internacional com frete confirmado pendente")
    if item.route.currency not in rates or not any(q.currency in rates for q in candidates):
        return Result(item, sale, foreign, reason="PTAX de fechamento atualizada pendente")
    options = [
        (q, *comparison(item, q, sale, rates))
        for q in candidates if q.currency in rates
    ]
    buy, regular, immunity = max(options, key=lambda value: (value[1].profit, value[0].observed_at))
    eligible = regular.profit > 0 and regular.profit >= item.minimum_profit and regular.margin >= item.target_margin
    return Result(item, sale, buy, buy, regular, immunity, eligible, "" if eligible else "Abaixo da meta no cenário com impostos")


def results(items, now=None):
    now = now or timezone.now()
    items = list(items)
    rates = current_fx(now)
    quotes = latest_by_reference(Quote.objects.filter(
        item_id__in=[item.pk for item in items], observed_at__range=(now - REFERENCE_AGE, now),
    ))
    grouped = {item.pk: [] for item in items}
    for quote in quotes:
        grouped[quote.item_id].append(quote)
    return [assess(item, grouped[item.pk], rates, now) for item in items]


@transaction.atomic
def refresh_alerts():
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [841_372_595])
    calculated = results(Item.objects.filter(active=True).select_related("route"))
    eligible = {r.item.pk: r for r in calculated if r.eligible}
    Alert.objects.filter(open=True).exclude(item_id__in=eligible).update(open=False)
    count = 0
    for item_id, result in eligible.items():
        _, created = Alert.objects.get_or_create(item_id=item_id, open=True, defaults={
            "profit": result.regular.profit, "margin": money(result.regular.margin),
            "buy": result.buy, "sale": result.sale,
        })
        count += created
    return count
