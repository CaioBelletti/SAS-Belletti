from decimal import Decimal
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models


class Currency(models.TextChoices):
    BRL = "BRL", "Real brasileiro"
    USD = "USD", "Dólar americano"
    EUR = "EUR", "Euro"
    JPY = "JPY", "Iene japonês"


FOREIGN = [Currency.USD, Currency.EUR, Currency.JPY]
POSITIVE = MinValueValidator(Decimal("0.01"))
NONNEGATIVE = MinValueValidator(0)
PERCENT = [NONNEGATIVE, MaxValueValidator(Decimal("99.99"))]
CODE = RegexValidator(r"^[a-z0-9][a-z0-9_-]*\Z", "Use letras minúsculas, números, hífen ou sublinhado.")
LIGA_HOSTS = {"ligamagic.com.br", "www.ligamagic.com.br"}
LIGA_URL = "https://www.ligamagic.com.br/"
BCB_URL = "https://dadosabertos.bcb.gov.br/dataset/taxas-de-cambio-todos-os-boletins-diarios"


def https_url(value):
    try:
        parsed = urlsplit(value)
    except ValueError as exc:
        raise ValidationError("Informe um link HTTPS válido.") from exc
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValidationError("Informe um link HTTPS sem credenciais.")


class Route(models.Model):
    class Provider(models.TextChoices):
        US_CLOSER = "uscloser", "USCloser"
        ZENMARKET = "zenmarket", "ZenMarket"
        DIRECT = "direct", "Envio direto"

    name = models.CharField("Nome do perfil logístico", max_length=100, unique=True)
    provider = models.CharField("Operador", max_length=12, choices=Provider)
    currency = models.CharField("Moeda das tarifas", max_length=3, choices=Currency)
    cardkingdom_domestic = models.DecimalField("Frete Card Kingdom aos EUA (USD)", null=True, blank=True, max_digits=12, decimal_places=2, validators=[NONNEGATIVE])
    international_shipping = models.DecimalField("Frete internacional unitário, na moeda do perfil", max_digits=12, decimal_places=2, validators=[NONNEGATIVE])
    insurance = models.DecimalField("Seguro unitário, na moeda do perfil", max_digits=12, decimal_places=2, default=0, validators=[NONNEGATIVE])
    service_fee = models.DecimalField("Serviço unitário, na moeda do perfil", max_digits=12, decimal_places=2, validators=[NONNEGATIVE])
    other_cost_brl = models.DecimalField("Outros custos unitários em BRL", max_digits=12, decimal_places=2, default=0, validators=[NONNEGATIVE])
    fx_fee = models.DecimalField("Spread, IOF e taxas de pagamento (%)", max_digits=5, decimal_places=2, default=0, validators=PERCENT)
    sale_fee = models.DecimalField("Comissões e tributos da revenda (%)", max_digits=5, decimal_places=2, validators=PERCENT)
    sale_expenses_brl = models.DecimalField("Despesas fixas da revenda (BRL)", max_digits=12, decimal_places=2, default=0, validators=[NONNEGATIVE])
    duty = models.DecimalField("Imposto de Importação (%)", max_digits=5, decimal_places=2, default=60, validators=PERCENT)
    icms = models.DecimalField("ICMS por dentro (%)", max_digits=5, decimal_places=2, validators=PERCENT)
    immunity_icms = models.DecimalField("ICMS no cenário hipotético (%)", max_digits=5, decimal_places=2, default=0, validators=PERCENT)
    evidence_url = models.URLField("Fonte ou orçamento do operador", validators=[https_url], max_length=500)
    valid_until = models.DateField("Orçamento válido até")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        expected = {self.Provider.US_CLOSER: Currency.USD, self.Provider.ZENMARKET: Currency.JPY}
        if self.provider in expected and self.currency != expected[self.provider]:
            raise ValidationError({"currency": "Selecione a moeda de cobrança do operador."})


class Item(models.Model):
    class Kind(models.TextChoices):
        SINGLE = "single", "Single"
        SEALED = "sealed", "Lacrado"

    class Finish(models.TextChoices):
        NORMAL = "normal", "Regular"
        FOIL = "foil", "Foil"
        ETCHED = "etched", "Etched"

    key = models.SlugField("Código de monitoramento", max_length=50, unique=True, validators=[CODE])
    name = models.CharField("Nome", max_length=200)
    kind = models.CharField("Tipo", max_length=6, choices=Kind)
    game = models.CharField("Jogo", max_length=80, default="Magic: The Gathering")
    edition = models.CharField("Edição", max_length=120)
    collector_number = models.CharField("Número de coleção", max_length=25, blank=True)
    language = models.CharField("Idioma", max_length=20)
    finish = models.CharField("Acabamento", max_length=6, choices=Finish, default=Finish.NORMAL)
    condition = models.CharField("Condição", max_length=40)
    product = models.ForeignKey("catalogo.Produto", verbose_name="Produto do catálogo SAS", null=True, blank=True, on_delete=models.SET_NULL)
    scryfall_id = models.UUIDField("ID Scryfall", null=True, blank=True)
    tcg_category = models.PositiveIntegerField("Categoria TCGplayer", null=True, blank=True, validators=[MinValueValidator(1)])
    tcg_group = models.PositiveIntegerField("Grupo TCGplayer", null=True, blank=True, validators=[MinValueValidator(1)])
    tcg_name = models.CharField("Nome exato na TCGplayer, se diferente", max_length=200, blank=True)
    tcg_product = models.PositiveIntegerField("Produto TCGplayer", null=True, blank=True, validators=[MinValueValidator(1)])
    cardkingdom_sealed_id = models.PositiveIntegerField("ID do lacrado na Card Kingdom", null=True, blank=True, validators=[MinValueValidator(1)])
    route = models.ForeignKey(Route, verbose_name="Perfil logístico", on_delete=models.PROTECT, null=True, blank=True)
    target_margin = models.DecimalField("Margem mínima (%)", max_digits=5, decimal_places=2, default=15, validators=PERCENT)
    minimum_profit = models.DecimalField("Lucro mínimo (BRL)", max_digits=12, decimal_places=2, default=0, validators=[NONNEGATIVE])
    active = models.BooleanField("Monitorar", default=True)

    class Meta:
        ordering = ["name", "key"]
        permissions = [("run_sync", "Pode sincronizar fontes TCG Hunter")]

    @property
    def variant(self):
        return " · ".join(filter(None, (self.edition, self.collector_number, self.language, self.get_finish_display(), self.condition)))

    @property
    def tcg_ids(self):
        return self.tcg_category, self.tcg_group, self.tcg_product

    def __str__(self):
        return f"{self.name} ({self.key})"

    def clean(self):
        super().clean()
        if self.kind == self.Kind.SINGLE and not self.collector_number:
            raise ValidationError({"collector_number": "Informe o número de coleção da impressão."})
        if self.scryfall_id and self.kind != self.Kind.SINGLE:
            raise ValidationError({"scryfall_id": "Scryfall cobre singles de Magic."})
        if self.cardkingdom_sealed_id and self.kind != self.Kind.SEALED:
            raise ValidationError({"cardkingdom_sealed_id": "O identificador é exclusivo de lacrados."})
        if any(self.tcg_ids) and not all(self.tcg_ids):
            raise ValidationError({"tcg_product": "Preencha categoria, grupo e produto TCGplayer na mesma configuração."})


class Quote(models.Model):
    class Source(models.TextChoices):
        SCRYFALL = "scryfall", "Scryfall"
        TCGCSV = "tcgcsv", "TCGplayer via TCGCSV"
        CARD_KINGDOM = "ck", "Card Kingdom"
        LIGA = "liga", "LigaMagic"
        INTERNATIONAL = "intl", "Oferta internacional"

    class Basis(models.TextChoices):
        REFERENCE = "reference", "Referência de mercado"
        OFFER = "offer", "Oferta disponível"

    item = models.ForeignKey(Item, related_name="quotes", on_delete=models.CASCADE)
    source = models.CharField(max_length=10, choices=Source)
    basis = models.CharField(max_length=9, choices=Basis)
    reference = models.CharField(max_length=64)
    currency = models.CharField(max_length=3, choices=Currency)
    value = models.DecimalField(max_digits=12, decimal_places=2, validators=[POSITIVE])
    domestic_shipping = models.DecimalField("Frete até o redirecionador, na moeda da oferta", max_digits=12, decimal_places=2, null=True, blank=True, validators=[NONNEGATIVE])
    url = models.URLField(max_length=500, validators=[https_url])
    route = models.ForeignKey(Route, verbose_name="Perfil do frete confirmado", on_delete=models.PROTECT, null=True, blank=True)
    observed_at = models.DateTimeField()
    available = models.BooleanField(default=True)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    def clean(self):
        super().clean()
        if self.source == self.Source.LIGA:
            https_url(self.url)
            url = urlsplit(self.url)
            if self.currency != Currency.BRL or url.hostname not in LIGA_HOSTS or (url.path in ("", "/") and not url.query):
                raise ValidationError("Informe BRL e um link da cotação ou do produto na LigaMagic.")
        if self.route_id and self.source != self.Source.INTERNATIONAL:
            raise ValidationError("Associe o frete confirmado somente a uma oferta internacional externa.")
        if self.source == self.Source.INTERNATIONAL:
            if self.currency not in FOREIGN or self.domestic_shipping is None:
                raise ValidationError("Informe moeda estrangeira e frete doméstico, usando zero quando for grátis.")
            if self.basis != self.Basis.OFFER:
                raise ValidationError("Use uma oferta identificada para o preço de aquisição.")
        if self.source in (self.Source.SCRYFALL, self.Source.TCGCSV) and self.basis != self.Basis.REFERENCE:
            raise ValidationError("As fontes de mercado fornecem preços de referência.")

    class Meta:
        ordering = ["-observed_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["item", "source", "reference", "observed_at"], name="hunter_unique_observation"),
            models.CheckConstraint(condition=models.Q(value__gt=0), name="hunter_positive_quote"),
        ]
        indexes = [models.Index(fields=["item", "source", "-observed_at"])]


class FxRate(models.Model):
    currency = models.CharField(max_length=3, choices=Currency)
    rate = models.DecimalField("PTAX venda em BRL", max_digits=14, decimal_places=8)
    quoted_at = models.DateTimeField()

    class Meta:
        ordering = ["-quoted_at"]
        constraints = [
            models.UniqueConstraint(fields=["currency", "quoted_at"], name="hunter_unique_ptax"),
            models.CheckConstraint(condition=models.Q(rate__gt=0), name="hunter_positive_ptax"),
        ]


class Alert(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="alerts")
    created_at = models.DateTimeField(auto_now_add=True)
    open = models.BooleanField(default=True)
    profit = models.DecimalField(max_digits=20, decimal_places=2)
    margin = models.DecimalField(max_digits=10, decimal_places=2)
    buy = models.ForeignKey(Quote, on_delete=models.PROTECT, related_name="+")
    sale = models.ForeignKey(Quote, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["item"], condition=models.Q(open=True), name="hunter_one_open_alert")]


class SyncState(models.Model):
    source = models.CharField(max_length=40, primary_key=True)
    last_attempt = models.DateTimeField()
    last_success = models.DateTimeField(null=True)
    message = models.CharField(max_length=240, blank=True)
    failed = models.BooleanField(default=False)


class DeckSample(models.Model):
    format = models.CharField(max_length=24, primary_key=True)
    event_name = models.CharField(max_length=160)
    event_date = models.DateField()
    source_url = models.URLField(max_length=400, validators=[https_url])
    deck_count = models.PositiveIntegerField()
    usage = models.JSONField(default=dict)
