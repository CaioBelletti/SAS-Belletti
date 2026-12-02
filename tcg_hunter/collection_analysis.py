from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal, ROUND_FLOOR
from math import ceil

from django.db.models import DecimalField, F, Q, Sum
from django.db.models.functions import Greatest
from django.db.models.functions import Lower
from django.utils import timezone

from catalogo.models import Produto
from vendas.models import ItemDevolucao, ItemVenda

from .calculation import HUNDRED, ONE, ZERO, money
from .collection_cards import card_key, resolve_cards
from .collection_input import CONDITION_LABELS, CONDITIONS, FINISH_LABELS, number_key
from .deck_samples import usage_for
from .models import DeckSample, Item, Quote
from .providers import normalize, positive_decimal
from .ranking import OFFER_AGE, current_fx, latest_by_reference

SALES_DAYS = 90
MIN_SALE_DAYS = 3
SCRYFALL_PRICE = {"normal": "usd", "foil": "usd_foil", "etched": "usd_etched"}
SCRYFALL_FINISH = {"normal": "nonfoil", "foil": "foil", "etched": "etched"}


@dataclass(frozen=True)
class MarketPrice:
    value: Decimal
    source: str
    url: str = ""


@dataclass(frozen=True)
class Sales:
    units: int
    sale_days: int
    price: Decimal | None
    stock: int

    @property
    def timing_supported(self):
        return self.sale_days >= MIN_SALE_DAYS and self.units > 0

    def sold_by(self, day, qty):
        return min(qty, max(0, self.units * day // SALES_DAYS - self.stock))


def weighted_median(price_units):
    threshold = (sum(units for _, units in price_units) + 1) // 2
    for price, units in sorted(price_units):
        threshold -= units
        if threshold <= 0:
            return money(price)
    return None


def local_sales(product_ids, now):
    if not product_ids:
        return {}
    start = now - timedelta(days=SALES_DAYS)
    sales = list(ItemVenda.objects.filter(
        produto_id__in=product_ids, venda__status="fechada", venda__fechada_em__range=(start, now),
    ).values_list("produto_id", "venda_id", "quantidade", "preco_unitario", "desconto",
                  "venda__fechada_em", "venda__desconto"))
    discount_orders = {sale: discount for _, sale, _, _, _, _, discount in sales if discount}
    receipts = ItemVenda.objects.filter(venda_id__in=discount_orders).values("venda_id").annotate(
        subtotal=Sum(Greatest(F("preco_unitario") * F("quantidade") - F("desconto"), ZERO,
                             output_field=DecimalField())),
    )
    factors = {
        row["venda_id"]: max(ZERO, ONE - discount_orders[row["venda_id"]] / row["subtotal"])
        for row in receipts if row["subtotal"] > 0
    }
    returns = ItemDevolucao.objects.filter(
        Q(devolucao__processada_em__lte=now) | Q(devolucao__processada_em__isnull=True),
        produto_id__in=product_ids, devolucao__processada=True,
        devolucao__venda__status="fechada", devolucao__venda__fechada_em__range=(start, now),
    ).values("produto_id", "devolucao__venda_id").annotate(units=Sum("quantidade"))
    returned = {(x["produto_id"], x["devolucao__venda_id"]): x["units"] for x in returns}
    orders = {}
    for product, sale, quantity, price, discount, stamp, _ in sales:
        units, total, day = orders.get((product, sale), (0, ZERO, timezone.localdate(stamp)))
        orders[product, sale] = (units + quantity, total + max(ZERO, price * quantity - discount), day)
    by_product = defaultdict(list)
    for (product, sale), (units, total, day) in orders.items():
        net_units = max(0, units - returned.get((product, sale), 0))
        if net_units:
            by_product[product].append((net_units, total * factors.get(sale, ONE) / units, day))
    return by_product


def signature(name, edition, number, language, finish, condition):
    return normalize(name), normalize(edition), number_key(number), language, finish, condition


def catalog_index(names):
    products = Produto.objects.filter(
        categoria__jogo_tcg="magic", ativo=True, reverse_holo=False, grading_empresa="",
        grading_nota__isnull=True,
    ).annotate(normalized_name=Lower("nome")).filter(normalized_name__in=names)
    index = defaultdict(list)
    for product in products:
        language = "ja" if product.idioma == "jp" else product.idioma
        key = signature(product.nome, product.edicao, product.numero_colecao, language,
                        "foil" if product.foil else "normal", product.estado_conservacao)
        index[key].append(product)
    return index


def liga_index(card_ids, now):
    records = latest_by_reference(Quote.objects.filter(
        source=Quote.Source.LIGA, item__scryfall_id__in=card_ids,
        item__kind=Item.Kind.SINGLE, observed_at__range=(now - OFFER_AGE, now),
    ).select_related("item"))
    results = {}
    for quote in records:
        if not quote.available or quote.basis != Quote.Basis.OFFER:
            continue
        item = quote.item
        condition = CONDITIONS.get(normalize(item.condition).replace("_", " "))
        key = (str(item.scryfall_id), item.language.casefold(), item.finish, condition)
        if key not in results or quote.value < results[key].value:
            results[key] = MarketPrice(quote.value, "Oferta LigaMagic registrada no Hunter", quote.url)
    return results


def identify(entries, cards):
    grouped = {}
    for entry in entries:
        card = cards.get(card_key(entry.identifier))
        key = card["id"] if card and entry.variant_complete else card_key(entry.identifier)
        # Keep conflicting names visible instead of attaching their quantity to a different card.
        key = (key, normalize(entry.name), entry.language, entry.finish, entry.condition)
        if key in grouped:
            old = grouped[key][0]
            evidence = entry if entry.price is not None and (old.price is None or entry.price < old.price) else old
            entry = replace(evidence, qty=old.qty + entry.qty)
        grouped[key] = (entry, card)
    return list(grouped.values())


@dataclass(frozen=True)
class Row:
    qty: int
    name: str
    variant: str
    url: str
    pending: str
    reference: Decimal | None
    price: MarketPrice | None
    sales: Sales | None
    days_avg: int | None
    sale_days_last: int | None
    projected_units: int
    net_unit: Decimal
    deck_rank: int | None
    decks: list
    edition: str


def variant_issue(entry, card):
    if not card:
        return "Impressão não localizada"
    if not entry.variant_complete:
        return "Confirme edição, número, idioma, acabamento e condição"
    if normalize(entry.name) not in {normalize(card["name"]), normalize(card.get("printed_name") or "")}:
        return "O nome diverge da impressão. Revise a linha."
    if SCRYFALL_FINISH[entry.finish] not in card.get("finishes", []):
        return "O acabamento diverge da impressão. Revise a linha."
    return ""


def summarize(entries, *, asking, target, fee, expenses, horizon, local_allowed):
    now = timezone.now()
    cards, provider_failed = resolve_cards(entries)
    resolved = identify(entries, cards)
    samples = list(DeckSample.objects.filter(event_date__range=(timezone.localdate() - timedelta(days=30), timezone.localdate())))
    names = {normalize(entry.name) for entry in entries} | {
        normalize(card["name"]) for card in cards.values() if card
    }
    indices = catalog_index(names) if local_allowed else {}
    history = local_sales({p.pk for variants in indices.values() for p in variants}, now)
    liga = liga_index({card["id"] for card in cards.values() if card}, now)
    fx = current_fx(now).get("USD")
    rows = []
    summary = defaultdict(lambda: {"quantity": 0, "priced": 0, "estimated": 0, "gross": ZERO})
    for entry, card in resolved:
        issue = variant_issue(entry, card)
        canonical = card["name"] if card else entry.name
        edition = entry.edition.upper() or "Edição a confirmar"
        variant = " · ".join(filter(None, (entry.edition.upper(), entry.number, entry.language,
                            FINISH_LABELS.get(entry.finish), CONDITION_LABELS.get(entry.condition))))
        if card and not (entry.edition and entry.number):
            suggestion = f'{card["set"].upper()} nº {card["collector_number"]}'
            variant = f"{variant} · referência {suggestion}" if variant else f"Referência {suggestion}"
        reference = None
        if card and fx and entry.language in ("", "en"):
            raw = card.get("prices", {}).get(SCRYFALL_PRICE.get(entry.finish or "normal"))
            if upstream := positive_decimal(raw):
                reference = money(upstream * fx)
        candidates, sales = [], None
        if not issue:
            if entry.price is not None:
                candidates.append(MarketPrice(entry.price, "Oferta brasileira informada", entry.url))
            if observed := liga.get((card["id"], entry.language, entry.finish, entry.condition)):
                candidates.append(observed)
            products = {
                p.pk: p for name in {entry.name, canonical} for set_name in {entry.edition, card.get("set_name", "")}
                for p in indices.get(signature(name, set_name, entry.number, entry.language, entry.finish, entry.condition), ())
            }
            if products:
                ledger = [row for pk in products for row in history.get(pk, ())]
                median = weighted_median([(price, units) for units, price, day in ledger if price > 0])
                sales = Sales(sum(row[0] for row in ledger), len({row[2] for row in ledger}), median,
                              sum(product.estoque_atual for product in products.values()))
                if median is not None:
                    candidates.append(MarketPrice(median, "Mediana de venda no SAS"))
        price = min(candidates, default=None, key=lambda target: target.value)
        avg = last = None
        projected = 0
        net = money(price.value * (ONE - fee / HUNDRED)) if price else ZERO
        if sales and sales.timing_supported:
            avg = ceil((sales.stock + (Decimal(entry.qty) + ONE) / 2) * SALES_DAYS / sales.units)
            last = ceil(Decimal(sales.stock + entry.qty) * SALES_DAYS / sales.units)
            if price and net > ZERO:
                projected = sales.sold_by(horizon, entry.qty)
        rows.append(Row(
            entry.qty, canonical, variant, card["scryfall_uri"] if card else "", issue, reference, price,
            sales, avg, last, projected, net, card.get("edhrec_rank") if card else None,
            usage_for(canonical, samples) if card else [], edition,
        ))
        group = summary[edition]
        group["quantity"] += entry.qty
        group["estimated"] += projected
        if price:
            group["priced"] += entry.qty
            group["gross"] += entry.qty * price.value
    rows.sort(key=lambda row: (-row.net_unit * row.projected_units, row.name))
    quantity = sum(row.qty for row in rows)
    valued = sum(row.qty for row in rows if row.price)
    projected = sum(row.projected_units for row in rows)
    projected_net = sum((row.net_unit * row.projected_units for row in rows), ZERO)
    ceiling = max(ZERO, projected_net * (ONE - target / HUNDRED) - expenses).quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    verdict = "Dados insuficientes para indicar compra"
    if projected_net:
        if asking is None:
            verdict = "Teto disponível para negociar"
        elif asking > ceiling:
            verdict = "Contrapropor ou comprar só uma seleção"
        elif projected == quantity:
            verdict = "Compra compatível com os parâmetros"
        else:
            verdict = "Avaliar compra parcial"
    recovery = None
    if asking is not None and projected_net >= asking + expenses:
        # Keep the same stock queue and daily pace used by the horizon projection.
        for day in range(1, horizon + 1):
            cash = sum((row.net_unit * row.sales.sold_by(day, row.qty)
                        for row in rows if row.projected_units), ZERO)
            if cash >= asking + expenses:
                recovery = day
                break
    with_timing = [row for row in rows if row.days_avg is not None]
    average_days = ceil(sum(row.qty * row.days_avg for row in with_timing) / sum(row.qty for row in with_timing)) if with_timing else None
    return {
        "rows": rows, "summary": sorted(summary.items()), "quantity": quantity, "valued": valued,
        "projected": projected, "projected_net": projected_net,
        "gross": sum(((row.price.value * row.qty) for row in rows if row.price), ZERO),
        "ceiling": ceiling if projected_net else None, "asking": asking, "verdict": verdict,
        "recovery": recovery, "horizon": horizon, "average_days": average_days, "timed_units": sum(row.qty for row in with_timing),
        "provider_failed": provider_failed, "local_allowed": local_allowed, "sample_count": len(samples),
    }
