import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import StringIO
import re

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from .imports import spreadsheet_amount
from .models import https_url

MAX_LINES = 300
MAX_BYTES = 120_000
MAX_QUANTITY = 10_000
COLUMNS = ("quantidade", "nome", "edicao", "numero", "idioma", "acabamento", "condicao", "preco_brl", "url")
CONDITIONS = {
    "m": "mint", "mint": "mint", "nm": "near_mint", "near mint": "near_mint",
    "ex": "excellent", "excellent": "excellent", "gd": "good", "good": "good",
    "lp": "light_played", "light played": "light_played", "pl": "played", "played": "played",
    "po": "poor", "poor": "poor",
}
FINISHES = {"regular": "normal", "normal": "normal", "nonfoil": "normal", "foil": "foil", "etched": "etched"}
CONDITION_LABELS = {"mint": "Mint", "near_mint": "Near Mint", "excellent": "Excellent", "good": "Good",
                    "light_played": "Light Played", "played": "Played", "poor": "Poor"}
FINISH_LABELS = {"normal": "Regular", "foil": "Foil", "etched": "Etched"}
LANGUAGES = {"en": "Inglês", "pt": "Português", "ja": "Japonês", "es": "Espanhol", "fr": "Francês",
             "de": "Alemão", "it": "Italiano", "ko": "Coreano", "zh-hans": "Chinês simplificado",
             "zh-hant": "Chinês tradicional", "ru": "Russo"}
LIST_ENTRY = re.compile(r"^(?:(\d+)[xX]?\s+)?(.+?)(?:\s+\(([a-zA-Z0-9]{2,10})\)\s+([\w★☆†–-]+))?$")


@dataclass(frozen=True)
class Entry:
    qty: int
    name: str
    edition: str
    number: str
    language: str
    finish: str
    condition: str
    price: Decimal | None
    url: str

    @property
    def identifier(self):
        if self.edition and self.number:
            return {"set": self.edition, "collector_number": self.number}
        if self.edition:
            return {"name": self.name, "set": self.edition}
        return {"name": self.name}

    @property
    def variant_complete(self):
        return bool(self.edition and self.number and self.language and self.finish and self.condition)


def number_key(value):
    value = value.split("/", 1)[0].strip().casefold()
    return str(int(value)) if value.isascii() and value.isdigit() else value


def read_rows(raw):
    first = raw.splitlines()[0]
    for delimiter in (";", ","):
        reader = csv.DictReader(StringIO(raw), delimiter=delimiter, strict=True)
        fields = reader.fieldnames or []
        if "nome" in fields and set(fields) <= set(COLUMNS) and len(fields) == len(set(fields)):
            for row in reader:
                if None in row or None in row.values():
                    raise ValidationError("Uma linha do CSV tem colunas a mais ou a menos que o cabeçalho.")
                yield row
            return
    if "nome" in re.split("[,;]", first):
        raise ValidationError("Use os cabeçalhos do modelo CSV.")
    for line in raw.splitlines():
        if not line.strip():
            continue
        match = LIST_ENTRY.fullmatch(line.strip())
        if not match:
            raise ValidationError("Uma linha da lista está em formato inválido.")
        qty, name, edition, number = match.groups()
        yield {"quantidade": qty or "1", "nome": name, "edicao": edition or "", "numero": number or ""}


def parse_entries(raw, defaults):
    raw = raw.lstrip("\ufeff").strip()
    if not raw:
        raise ValidationError("Cole uma lista ou selecione um CSV.")
    if len(raw.encode()) > MAX_BYTES:
        raise ValidationError("A lista excede 120 kB.")
    entries = []
    for line, raw_values in enumerate(read_rows(raw), 1):
        if len(entries) >= MAX_LINES:
            raise ValidationError("Analise até 300 linhas por vez.")
        fields = {k: (v or "").strip() for k, v in raw_values.items()}
        try:
            qty = int(fields.get("quantidade") or "1")
            name = fields["nome"]
            edition = fields.get("edicao", "").casefold()
            number = number_key(fields.get("numero", ""))
            language = (fields.get("idioma") or defaults.get("language") or "").casefold()
            language = "ja" if language == "jp" else language
            finish_raw = (fields.get("acabamento") or defaults.get("finish") or "").casefold()
            condition_raw = (fields.get("condicao") or defaults.get("condition") or "").casefold().replace("_", " ")
            finish = FINISHES.get(finish_raw, "")
            condition = CONDITIONS.get(condition_raw, "")
            if not name or len(name) > 200 or not 1 <= qty <= MAX_QUANTITY:
                raise ValidationError("Informe um nome e uma quantidade válida.")
            if edition and not re.fullmatch("[a-z0-9]{2,10}", edition):
                raise ValidationError("Use o código da edição, por exemplo CMD ou J25.")
            if number and (not edition or not re.fullmatch(r"[\w★☆†–-]{1,25}", number)):
                raise ValidationError("Informe a edição junto do número de coleção.")
            if (language and language not in LANGUAGES) or (finish_raw and not finish) or (condition_raw and not condition):
                raise ValidationError("Confira idioma, acabamento e condição.")
            amount = fields.get("preco_brl")
            url = fields.get("url", "")
            price = Decimal(spreadsheet_amount(amount)) if amount else None
            if price is not None:
                if not price.is_finite() or not Decimal("0.01") <= price <= Decimal("9999999.99") or price.as_tuple().exponent < -2:
                    raise ValidationError("Informe um preço unitário em reais com até dois decimais.")
                if not url or len(url) > 500:
                    raise ValidationError("Associe o preço em reais ao link da oferta consultada.")
                URLValidator(schemes=["https"])(url)
                https_url(url)
            entries.append(Entry(qty, name, edition, number, language, finish, condition, price, url))
        except (ValueError, InvalidOperation):
            raise ValidationError(f"Linha {line}: quantidade ou preço inválido.") from None
        except ValidationError as exc:
            raise ValidationError(f"Linha {line}: {exc.messages[0]}") from None
    if not entries or sum(e.qty for e in entries) > MAX_QUANTITY:
        raise ValidationError("Informe entre 1 e 10.000 cartas por análise.")
    return entries
