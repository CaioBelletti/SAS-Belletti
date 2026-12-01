from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import time
from urllib.parse import quote, urlencode, urljoin, urlsplit
from zoneinfo import ZoneInfo

import ijson
import requests
from django.core.cache import cache
from django.utils import timezone

from .models import Currency, Item, Quote

PTAX = "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata"
CK_URL = "https://api.cardkingdom.com/api/"
CK_STORE = "https://www.cardkingdom.com/"
TCGCSV_URL = "https://tcgcsv.com/"
SAO_PAULO = ZoneInfo("America/Sao_Paulo")
PACIFIC = ZoneInfo("America/Los_Angeles")
SCRYFALL_FIELDS = {"normal": {"usd": "USD", "eur": "EUR"}, "foil": {"usd_foil": "USD", "eur_foil": "EUR"}, "etched": {"usd_etched": "USD"}}
CK_CONDITION = {"near mint": "nm", "excellent": "ex", "very good": "vg", "good": "g"}


class ProviderError(Exception):
    pass


def session():
    client = requests.Session()
    client.headers.update({"User-Agent": "BellettiTCGHunter/1.0", "Accept": "application/json"})
    return client


def response(client, url, **kwargs):
    result = client.get(url, timeout=(5, 25), allow_redirects=False, **kwargs)
    if result.status_code in (502, 503, 504):
        result.close()
        time.sleep(1)
        result = client.get(url, timeout=(5, 25), allow_redirects=False, **kwargs)
    if result.status_code != 200:
        result.close()
        raise ProviderError(f"A fonte respondeu HTTP {result.status_code}.")
    return result


def get_json(client, url, **kwargs):
    with response(client, url, **kwargs) as result:
        return result.json(parse_float=Decimal)


def positive_decimal(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and 0 < number < 10**10 else None


def normalize(value):
    return " ".join(value.split()).casefold()


def observation(item, source, reference, currency, value, url, observed, *, offer=False, available=True):
    return Quote(
        item=item, source=source, reference=str(reference), currency=currency,
        value=value, url=url, observed_at=observed, available=available,
        basis=Quote.Basis.OFFER if offer else Quote.Basis.REFERENCE,
    )


def ptax(client):
    now = timezone.localdate()
    rows = []
    errors = []
    for currency in (Currency.USD, Currency.EUR, Currency.JPY):
        try:
            # The Olinda gateway interprets + literally in OData filters.
            query = urlencode({
                "@moeda": f"'{currency}'",
                "@dataInicial": f"'{now - timedelta(days=10):%m-%d-%Y}'",
                "@dataFinalCotacao": f"'{now:%m-%d-%Y}'",
                "$filter": "tipoBoletim eq 'Fechamento'",
                "$orderby": "dataHoraCotacao desc",
                "$top": 1,
                "$format": "json",
            }, quote_via=quote)
            endpoint = "CotacaoMoedaPeriodo(moeda=@moeda,dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
            row = get_json(client, f"{PTAX}/{endpoint}?{query}")["value"][0]
            rate = positive_decimal(row["cotacaoVenda"])
            if not rate or row["tipoBoletim"] != "Fechamento":
                raise ProviderError("Boletim de fechamento inválido.")
            when = datetime.fromisoformat(row["dataHoraCotacao"]).replace(tzinfo=SAO_PAULO)
            rows.append((currency, when, rate))
        except (ProviderError, requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            errors.append(currency)
    return rows, errors


SCRYFALL_LOOKUP_COOLDOWN = "hunter:scryfall:cooldown"


def lookup_printing(edition, number, language):
    edition, language = edition.lower(), language.lower()
    segments = "/".join(quote(part, safe="") for part in (edition, number, language))
    key = f"hunter:printing:{segments}"
    found = cache.get(key)
    if found:
        return found
    if cache.get(SCRYFALL_LOOKUP_COOLDOWN):
        raise ProviderError("A Scryfall pediu uma pausa nas consultas. Tente mais tarde.")
    if not cache.add("hunter:scryfall:lookup", True, 1):
        raise ProviderError("Aguarde um segundo para consultar outra impressão.")
    with session() as client:
        try:
            card = get_json(client, f"https://api.scryfall.com/cards/{segments}")
        except ProviderError as exc:
            if "HTTP 429" in str(exc):
                cache.set(SCRYFALL_LOOKUP_COOLDOWN, True, 900)
            if "HTTP 404" in str(exc):
                raise ProviderError("Impressão não encontrada. Confira edição, número e idioma.") from exc
            raise
    if (
        card["set"].lower() != edition or card["lang"].lower() != language
        or card["collector_number"].casefold() != number.casefold() or "paper" not in card["games"]
    ):
        raise ProviderError("A Scryfall não retornou a impressão física informada.")
    cache.set(key, card, 3600)
    return card


def scryfall(client, items, now):
    rows, errors = [], []
    if cache.get(SCRYFALL_LOOKUP_COOLDOWN):
        return rows, ["pausa solicitada pela Scryfall"]
    requested = defaultdict(list)
    for item in items:
        if item.scryfall_id:
            requested[item.scryfall_id].append(item)
    at = now.replace(microsecond=0)
    for identifier, variants in requested.items():
        time.sleep(0.12)
        try:
            card = get_json(client, f"https://api.scryfall.com/cards/{identifier}")
            for item in variants:
                if (
                    card["id"] != str(identifier) or card["lang"].lower() != item.language.lower()
                    or card["set"].lower() != item.edition.lower()
                    or card["collector_number"].casefold() != item.collector_number.casefold()
                    or normalize(card["name"]) != normalize(item.name)
                    or ("nonfoil" if item.finish == "normal" else item.finish) not in card["finishes"] or "paper" not in card["games"]
                ):
                    errors.append(item.key)
                    continue
                for field, currency in SCRYFALL_FIELDS[item.finish].items():
                    value = positive_decimal(card["prices"].get(field))
                    if value:
                        rows.append(observation(item, Quote.Source.SCRYFALL, field, currency, value, card["scryfall_uri"], at))
        except ProviderError as exc:
            if "HTTP 429" in str(exc):
                cache.set(SCRYFALL_LOOKUP_COOLDOWN, True, 900)
                errors.append("limite HTTP 429")
                break
            errors.extend(item.key for item in variants)
        except (requests.RequestException, KeyError, ValueError, TypeError):
            errors.extend(item.key for item in variants)
    return rows, errors


def tcgcsv(client, items):
    requested = defaultdict(list)
    for item in items:
        if all(item.tcg_ids):
            requested[item.tcg_ids[:2]].append(item)
    if not requested:
        return [], []
    with response(client, f"{TCGCSV_URL}last-updated.txt", headers={"Accept": "text/plain"}) as result:
        stamp = datetime.fromisoformat(result.text.strip())
    if timezone.is_naive(stamp):
        raise ProviderError("Horário da publicação TCGCSV inválido.")
    # A new item may still require the current release. Only revisit its own group.
    received = set(Quote.objects.filter(
        source=Quote.Source.TCGCSV, observed_at=stamp,
    ).values_list("item_id", flat=True))
    requested = {
        group: [item for item in candidates if item.pk not in received]
        for group, candidates in requested.items()
    }
    rows, errors = [], []
    for (category, group), matches in requested.items():
        if not matches:
            continue
        root = f"{TCGCSV_URL}tcgplayer/{category}/{group}/"
        try:
            time.sleep(0.12)
            products = get_json(client, root + "products")
            time.sleep(0.12)
            prices = get_json(client, root + "prices")
            if products["success"] is not True or prices["success"] is not True:
                raise ProviderError("Coleção TCGCSV incompleta.")
            catalog = {p["productId"]: p for p in products["results"]}
            by_id = {(r["productId"], r["subTypeName"].casefold()): r for r in prices["results"]}
            for item in matches:
                product = catalog.get(item.tcg_product)
                if not product or normalize(product["name"]) != normalize(item.tcg_name or item.name):
                    errors.append(item.key)
                    continue
                attributes = {part["name"]: part["value"] for part in product.get("extendedData", [])}
                number = attributes.get("Number")
                catalog_matches = (
                    item.kind == Item.Kind.SEALED and not (number or attributes.get("Rarity"))
                    or item.kind == Item.Kind.SINGLE and number and item.collector_number.casefold() == str(number).casefold()
                )
                if not catalog_matches or item.language.lower() != "en":
                    errors.append(item.key)
                    continue
                row = by_id.get((item.tcg_product, item.finish))
                value = positive_decimal(row.get("marketPrice")) if row else None
                if value:
                    rows.append(observation(item, Quote.Source.TCGCSV, item.tcg_product, Currency.USD, value, product["url"], stamp))
        except ProviderError as exc:
            if "HTTP 429" in str(exc):
                errors.append("limite HTTP 429")
                break
            errors.extend(i.key for i in matches)
        except (requests.RequestException, KeyError, ValueError, TypeError):
            errors.extend(i.key for i in matches)
    return rows, errors


def card_kingdom(client, items, kind):
    singles = kind == Item.Kind.SINGLE
    requested = defaultdict(list)
    for item in items:
        if item.kind != kind or item.language.casefold() != "en":
            continue
        if singles and item.scryfall_id and item.finish != Item.Finish.ETCHED and item.condition.casefold() in CK_CONDITION:
            requested[str(item.scryfall_id)].append(item)
        elif not singles and item.cardkingdom_sealed_id and item.condition.casefold() == "lacrado":
            requested[item.cardkingdom_sealed_id].append(item)
    if not requested:
        return [], []

    endpoint = "v2/pricelist" if singles else "sealed_pricelist"
    from .ranking import latest_by_reference

    item_ids = [i.pk for matches in requested.values() for i in matches]
    previous = {
        (q.item_id, q.reference): q for q in latest_by_reference(
            Quote.objects.filter(item_id__in=item_ids, source=Quote.Source.CARD_KINGDOM).select_related("item")
        )
    }
    rows, seen = [], set()
    with response(client, CK_URL + endpoint, stream=True) as result:
        # The singles catalogue can exceed 60 MB. Process one JSON object at a time.
        result.raw.decode_content = True
        events = ijson.parse(result.raw)
        date = next((value for prefix, event, value in events if prefix == "meta.created_at" and event == "string"), None)
        if not date:
            raise ProviderError("O catálogo Card Kingdom não informou a data.")
        published = datetime.fromisoformat(date).replace(tzinfo=PACIFIC)
        for record in ijson.items(events, "data.item"):
            key = record.get("scryfall_id") if singles else record.get("id")
            for item in requested.get(key, ()):
                if normalize(item.name) != normalize(record["name"]):
                    continue
                if singles and (str(record["is_foil"]).lower() == "true") != (item.finish == Item.Finish.FOIL):
                    continue
                if singles:
                    condition = CK_CONDITION[item.condition.casefold()]
                    data = record.get("condition_values") or {}
                    value, quantity = data.get(f"{condition}_price"), data.get(f"{condition}_qty")
                else:
                    value, quantity = record.get("price_retail"), record.get("qty_retail")
                seen.add(item.pk)
                amount = positive_decimal(value)
                in_stock = bool(amount and quantity and int(quantity) > 0)
                latest = None
                if not in_stock:
                    latest = previous.get((item.pk, str(record["id"])))
                    if not latest or not latest.available:
                        continue
                url = urljoin(CK_STORE, record["url"])
                if urlsplit(url).hostname != "www.cardkingdom.com":
                    raise ProviderError("O catálogo Card Kingdom retornou um link inválido.")
                rows.append(observation(
                    item, Quote.Source.CARD_KINGDOM, record["id"], Currency.USD, amount or latest.value,
                    url, published, offer=True, available=in_stock,
                ))
    # A publication can remove a listing completely. Supersede its last available observation.
    observed_refs = {(row.item_id, row.reference) for row in rows}
    for prior in previous.values():
        if not prior.available or prior.observed_at >= published or (prior.item_id, prior.reference) in observed_refs:
            continue
        rows.append(observation(
            prior.item, Quote.Source.CARD_KINGDOM, prior.reference, Currency.USD, prior.value,
            prior.url, published, offer=True, available=False,
        ))
    return rows, [i.key for matches in requested.values() for i in matches if i.pk not in seen]
