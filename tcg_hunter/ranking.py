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


def domestic_freight(quote, route):
    if quote.source == Quote.Source.CARD_KINGDOM and route.provider == route.Provider.US_CLOSER:
        return route.cardkingdom_domestic
    if quote.source == Quote.Source.INTERNATIONAL and quote.route_id == route.pk:
        return quote.domestic_shipping
    return None


def comparison(item, buy, sale, rates):
    route = item.route
    rate = rates[buy.currency]
    route_fx = rates[route.currency]
    domestic = domestic_freight(buy, route)
    values = Inputs(
        buy.value, rate, sale.value, money(domestic * rate),
        money(route.international_shipping * route_fx), money(route.insurance * route_fx),
        money(route.service_fee * route_fx), route.other_cost_brl, route.fx_fee, route.duty, route.icms,
        route.sale_fee, route.sale_expenses_brl, item.target_margin, item.minimum_profit,
    )
    return calculate(values), calculate(replace(values, duty_pct=Decimal(0), icms_pct=route.immunity_icms))


@dataclass(frozen=True)
class Check:
    key: str
    label: str
    message: str
    passed: bool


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
    ready: bool = False
    checks: tuple[Check, ...] = ()
    foreign_brl: Decimal | None = None
    gross_difference: Decimal | None = None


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
    offers = [q for q in references if q.basis == Quote.Basis.OFFER and q.observed_at >= offers_at]
    foreign = next(iter(offers), None) or next((q for q in references if q.basis == Quote.Basis.REFERENCE), None)
    shown_sale = sale or reference

    route = item.route
    route_valid = bool(route and route.valid_until >= timezone.localdate(now))
    candidates = [q for q in offers if route and domestic_freight(q, route) is not None]
    priced = [q for q in candidates if q.currency in rates]
    fx_ready = bool(route and route.currency in rates and priced)
    foreign_message = "Oferta internacional com frete confirmado pendente"
    if not route:
        foreign_message = "Vincule a rota para conferir o frete da oferta internacional"
    elif any(q.source == Quote.Source.CARD_KINGDOM for q in offers) and route.provider == route.Provider.US_CLOSER:
        foreign_message = "Confirme o frete Card Kingdom até o endereço da USCloser"
    checks = (
        Check("liga", "Oferta na LigaMagic", "Oferta equivalente na LigaMagic pendente", bool(sale)),
        Check("route", "Orçamento logístico", "Perfil logístico com orçamento válido pendente", route_valid),
        Check("buy", "Oferta internacional e frete", foreign_message, bool(candidates)),
        Check("fx", "Câmbio PTAX", "PTAX de fechamento atualizada pendente" if candidates else
              "O câmbio será conferido a partir das moedas da oferta e da rota", fx_ready),
    )

    buy = None
    regular = immunity = None
    ready = all(check.passed for check in checks)
    if ready:
        options = [(q, *comparison(item, q, sale, rates)) for q in priced]
        buy, regular, immunity = max(options, key=lambda value: (value[1].profit, value[0].observed_at))
        foreign = buy
    foreign_brl = money(foreign.value * rates[foreign.currency]) if foreign and foreign.currency in rates else None
    difference = shown_sale.value - foreign_brl if shown_sale and foreign_brl is not None else None
    eligible = bool(item.active and regular and regular.profit > 0 and
                    regular.profit >= item.minimum_profit and regular.margin >= item.target_margin)
    reason = "Monitoramento pausado"
    if item.active:
        reason = next((check.message for check in checks if not check.passed), "")
        if ready and not eligible:
            reason = "Abaixo da meta no cenário com impostos"
    return Result(
        item=item, sale=shown_sale, foreign=foreign, buy=buy, regular=regular, immunity=immunity,
        eligible=eligible, reason=reason, ready=ready, checks=checks, foreign_brl=foreign_brl,
        gross_difference=difference,
    )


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
