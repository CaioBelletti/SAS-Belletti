from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Currency, FOREIGN, Item, LIGA_URL, Quote, Route

OPERATORS = {
    Route.Provider.US_CLOSER: "https://www.uscloser.com/pt/terms-and-policies",
    Route.Provider.ZENMARKET: "https://zenmarket.jp/pt/fees.aspx",
}


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = [
            "name", "key", "kind", "game", "edition", "collector_number", "language", "finish", "condition",
            "product", "scryfall_id", "cardkingdom_sealed_id", "tcg_category", "tcg_group", "tcg_product", "tcg_name",
            "route", "target_margin", "minimum_profit", "active",
        ]
        help_texts = {
            "edition": "Use o código da edição para itens Scryfall (por exemplo, CMD).",
            "language": "Use o código da impressão, por exemplo en, pt ou ja.",
            "condition": "Card Kingdom reconhece Near Mint, Excellent, Very Good, Good e Lacrado.",
            "scryfall_id": "Use o UUID da impressão e confira o acabamento e o número de coleção.",
            "product": "Vínculo opcional para consultar a ficha no SAS.",
        }


class PrintingLookupForm(forms.Form):
    edicao = forms.RegexField(label="Código da edição", regex=r"^[a-zA-Z0-9]{2,10}$", max_length=10)
    numero = forms.RegexField(label="Número de coleção", regex=r"^[\w★☆†–-]+$", max_length=25)
    idioma = forms.RegexField(label="Idioma da impressão", regex=r"^[a-zA-Z-]{2,12}$", max_length=12, initial="en")


class RouteForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            for field in ("provider", "currency"):
                self.fields[field].disabled = True

    class Meta:
        model = Route
        fields = "__all__"
        widgets = {"valid_until": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}
        help_texts = {
            "international_shipping": "Informe o frete rateado por item na rota escolhida.",
            "cardkingdom_domestic": "Só para USCloser. Deixe em branco enquanto o frete da loja até o endereço americano estiver pendente.",
            "immunity_icms": "Use a alíquota sustentada pela análise fiscal da operação.",
        }


MANUAL_SOURCES = [(Quote.Source.LIGA, "LigaMagic"), (Quote.Source.INTERNATIONAL, "Oferta internacional")]
CURRENCIES = [(key, Currency(key).label) for key in FOREIGN]


class EvidenceForm(forms.Form):
    source = forms.ChoiceField(label="Fonte", choices=MANUAL_SOURCES)
    basis = forms.ChoiceField(label="Tipo de evidência", choices=Quote.Basis, initial=Quote.Basis.OFFER)
    value = forms.DecimalField(label="Preço unitário", min_value=Decimal("0.01"), max_digits=12, decimal_places=2)
    currency = forms.ChoiceField(label="Moeda", choices=Currency)
    domestic_shipping = forms.DecimalField(label="Frete até o redirecionador, na moeda da oferta", required=False,
        min_value=0, max_digits=12, decimal_places=2, help_text="Para oferta internacional, informe zero se o frete for grátis.")
    route = forms.ModelChoiceField(label="Perfil do frete confirmado", queryset=Route.objects.all(), required=False,
        help_text="Preencha para usar uma oferta internacional no ranking desse perfil.")
    url = forms.URLField(label="Link do anúncio ou da consulta", max_length=500, assume_scheme="https")
    observed_at = forms.DateTimeField(label="Data e hora da consulta (Brasília)", input_formats=["%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M:%S", attrs={"type": "datetime-local", "step": 1}))
    available = forms.BooleanField(label="Preço disponível", required=False, initial=True)
    confirmed = forms.BooleanField(label="Conferi a variante e a quantidade unitária. Para oferta externa, conferi o frete da rota selecionada.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["observed_at"].initial = timezone.localtime().replace(microsecond=0)
        self.fields["url"].help_text = f"Para LigaMagic, use um link de {LIGA_URL}"


class ImportForm(forms.Form):
    source = forms.ChoiceField(label="Fonte", choices=MANUAL_SOURCES)
    payload = forms.FileField(label="Arquivo CSV", widget=forms.FileInput(attrs={"accept": ".csv,text/csv"}))
    confirmed = forms.BooleanField(label="Conferi o pareamento das variantes e a origem das cotações.")


def amount(label, *, initial=None, pct=False, positive=False):
    return forms.DecimalField(label=label, initial=initial, min_value=Decimal("0.01") if positive else 0,
        max_value=Decimal("99.99") if pct else None, max_digits=5 if pct else 12, decimal_places=2)


class SimulationForm(forms.Form):
    route = forms.ModelChoiceField(label="Perfil logístico", queryset=Route.objects.all())
    currency = forms.ChoiceField(label="Moeda da compra", choices=CURRENCIES)
    buy = amount("Preço de compra unitário", positive=True)
    domestic = amount("Frete doméstico unitário (moeda da compra)", initial=0)
    sale = amount("Preço bruto de revenda (BRL)", positive=True)
    target = amount("Margem mínima (%)", initial=15, pct=True)
    min_profit = amount("Lucro mínimo (BRL)", initial=0)
