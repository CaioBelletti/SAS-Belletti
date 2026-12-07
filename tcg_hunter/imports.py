import csv
import re
from collections import Counter
from hashlib import sha256
from io import StringIO
from itertools import islice
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import Item, LIGA_HOSTS, Quote, Route, https_url
from .providers import ProviderError, response
from .reporting import sheet_text

CSV_COLUMNS = ("item", "variante", "preco", "moeda", "frete", "url", "observado_em", "tipo", "disponivel")
ROUTE_COLUMN = "rota"
MAX_BYTES = 512_000
MAX_ROWS = 1000


def quote_from_evidence(item, *, source, basis, currency, value, domestic_shipping, url,
                        observed_at, available, entered_by=None, route=None):
    if timezone.is_naive(observed_at) or observed_at > timezone.now():
        raise ValidationError("A data de observação deve estar no passado.")
    https_url(url)
    parsed = urlsplit(url)
    # Ignore fragments when identifying the same listing.
    # Keep the query because marketplace IDs can be encoded there.
    identifier = parsed._replace(netloc=parsed.netloc.lower(), fragment="").geturl()
    if route is not None:
        identifier += f"\nrota:{route.pk}"
    quote = Quote(
        item=item, source=source, basis=basis, currency=currency, value=value,
        domestic_shipping=domestic_shipping, url=url, observed_at=observed_at,
        reference=sha256(identifier.encode()).hexdigest(), available=available, entered_by=entered_by, route=route,
    )
    quote.full_clean(validate_unique=False, validate_constraints=False)
    return quote


def save_observations(quotes):
    added = 0
    with transaction.atomic():
        for quote in quotes:
            quote.full_clean(validate_unique=False, validate_constraints=False)
            fields = {
                "item": quote.item, "source": quote.source, "reference": quote.reference,
                "observed_at": quote.observed_at,
            }
            details = {
                "value": quote.value, "currency": quote.currency, "basis": quote.basis,
                "url": quote.url, "domestic_shipping": quote.domestic_shipping,
                "available": quote.available, "entered_by": quote.entered_by, "route": quote.route,
            }
            existing, created = Quote.objects.get_or_create(**fields, defaults=details)
            if not created and any(
                getattr(existing, field) != details[field]
                for field in ("value", "currency", "basis", "domestic_shipping", "available")
            ):
                raise ValidationError("A fonte já tem uma observação diferente para esse anúncio e horário.")
            added += created
    return added


def spreadsheet_amount(value):
    value = value.strip()
    if re.fullmatch(r"[0-9]+,[0-9]{1,2}", value):
        return value.replace(",", ".")
    if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]{1,2}", value):
        return value.replace(".", "").replace(",", ".")
    return value


def parse_csv(payload, source, entered_by=None):
    if len(payload) > MAX_BYTES:
        raise ValidationError("O arquivo excede 512 kB.")
    decoded = payload.decode("utf-8-sig")
    headers = (Counter(CSV_COLUMNS), Counter((*CSV_COLUMNS, ROUTE_COLUMN)))
    for delimiter in (",", ";"):
        reader = csv.DictReader(StringIO(decoded), delimiter=delimiter, strict=True)
        try:
            if Counter(reader.fieldnames or ()) in headers:
                break
        except csv.Error:
            continue
    else:
        raise ValidationError("Confira os cabeçalhos do modelo CSV.")
    rows = list(islice(reader, MAX_ROWS + 1))
    if len(rows) > MAX_ROWS:
        raise ValidationError("O CSV excede 1.000 cotações.")
    by_key = Item.objects.in_bulk({(row.get("item") or "").strip() for row in rows}, field_name="key")
    routes = Route.objects.in_bulk({
        (row.get(ROUTE_COLUMN) or "").strip() for row in rows if row.get(ROUTE_COLUMN)
    }, field_name="name")
    quotes = []
    for line, row in enumerate(rows, 2):
        try:
            if None in row or None in row.values():
                raise ValidationError("Quantidade incorreta de colunas.")
            item = by_key.get(row["item"].strip())
            if not item or row["variante"].strip() not in (item.variant, sheet_text(item.variant)):
                raise ValidationError("Código ou variante diverge do item monitorado.")
            timestamp = parse_datetime(row["observado_em"])
            if not timestamp or timezone.is_naive(timestamp):
                raise ValidationError("Use hora ISO 8601 com fuso horário.")
            route_name = (row.get(ROUTE_COLUMN) or "").strip()
            route = routes.get(route_name)
            if route_name and not route:
                raise ValidationError("O nome do perfil logístico diverge do cadastro.")
            if row["disponivel"] not in ("0", "1"):
                raise ValidationError("Use 1 para disponível ou 0 para retirada.")
            quotes.append(quote_from_evidence(
                item, source=source, basis=row["tipo"], currency=row["moeda"],
                value=spreadsheet_amount(row["preco"]), domestic_shipping=spreadsheet_amount(row["frete"]) or None,
                url=row["url"], observed_at=timestamp, available=row["disponivel"] == "1",
                entered_by=entered_by, route=route,
            ))
        except ValidationError as exc:
            raise ValidationError(f"Linha {line}. {' '.join(exc.messages)}") from None
        except ValueError:
            raise ValidationError(f"Linha {line}. Há um valor inválido.") from None
    if not quotes:
        raise ValidationError("O CSV não contém cotações.")
    return quotes


def fetch_feed(client, url, token, source):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ProviderError("Configure um endereço HTTPS válido para o feed.")
    if parsed.hostname in LIGA_HOSTS:
        raise ProviderError("A LigaMagic não fornece um feed autorizado. Use um CSV da equipe.")
    headers = {"Accept": "text/csv"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with response(client, url, headers=headers, stream=True) as result:
        payload = bytearray()
        for block in result.iter_content(8192):
            payload.extend(block)
            if len(payload) > MAX_BYTES:
                raise ProviderError("O feed excedeu 512 kB.")
    return parse_csv(payload, source)
