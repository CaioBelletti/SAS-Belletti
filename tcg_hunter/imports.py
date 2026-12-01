import csv
from collections import Counter
from hashlib import sha256
from io import StringIO
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import Item, LIGA_HOSTS, Quote, https_url
from .providers import ProviderError, response

CSV_COLUMNS = ("item", "variante", "preco", "moeda", "frete", "url", "observado_em", "tipo", "disponivel")
MAX_BYTES = 512_000
MAX_ROWS = 1000


def quote_from_evidence(item, *, source, basis, currency, value, domestic_shipping, url,
                        observed_at, available, entered_by=None):
    if observed_at > timezone.now():
        raise ValidationError("A data de observação deve estar no passado.")
    https_url(url)
    parsed = urlsplit(url)
    # Ignore fragments when identifying the same listing.
    # Keep the query because marketplace IDs can be encoded there.
    identifier = parsed._replace(fragment="").geturl()
    quote = Quote(
        item=item, source=source, basis=basis, currency=currency, value=value,
        domestic_shipping=domestic_shipping, url=url, observed_at=observed_at,
        reference=sha256(identifier.encode()).hexdigest(), available=available, entered_by=entered_by,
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
                "available": quote.available, "entered_by": quote.entered_by,
            }
            existing, created = Quote.objects.get_or_create(**fields, defaults=details)
            if not created and any(
                getattr(existing, field) != details[field]
                for field in ("value", "currency", "basis", "domestic_shipping", "available")
            ):
                raise ValidationError("A fonte já tem uma observação diferente para esse anúncio e horário.")
            added += created
    return added


def parse_csv(payload, source, entered_by=None):
    if len(payload) > MAX_BYTES:
        raise ValidationError("O arquivo excede 512 kB.")
    by_key = Item.objects.in_bulk(field_name="key")
    reader = csv.DictReader(StringIO(payload.decode("utf-8-sig")), strict=True)
    if reader.fieldnames is None or Counter(reader.fieldnames) != Counter(CSV_COLUMNS):
        raise ValidationError("Confira os cabeçalhos do modelo CSV.")
    quotes = []
    for line, row in enumerate(reader, 2):
        if line > MAX_ROWS + 1:
            raise ValidationError("O CSV excede 1.000 cotações.")
        try:
            if None in row or None in row.values():
                raise ValidationError("Quantidade incorreta de colunas.")
            item = by_key.get(row["item"].strip())
            if not item or item.variant != row["variante"].strip():
                raise ValidationError("Código ou variante diverge do item monitorado.")
            timestamp = parse_datetime(row["observado_em"])
            if not timestamp or timezone.is_naive(timestamp):
                raise ValidationError("Use hora ISO 8601 com fuso horário.")
            if row["disponivel"] not in ("0", "1"):
                raise ValidationError("Use 1 para disponível ou 0 para retirada.")
            quotes.append(quote_from_evidence(
                item, source=source, basis=row["tipo"], currency=row["moeda"],
                value=row["preco"], domestic_shipping=row["frete"] or None,
                url=row["url"], observed_at=timestamp, available=row["disponivel"] == "1",
                entered_by=entered_by,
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
