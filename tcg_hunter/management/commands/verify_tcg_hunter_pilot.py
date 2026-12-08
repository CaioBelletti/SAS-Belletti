from datetime import timedelta
from os import environ

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from tcg_hunter.models import FxRate, Quote


class Command(BaseCommand):
    help = "Confere a persistência de cotações reais e da PTAX no piloto de homologação."

    def handle(self, *args, **options):
        if not settings.TCG_HUNTER_ENABLED or environ.get("BELLETTI_HOMOLOGACAO") != "1":
            raise CommandError("A verificação de piloto exige o ambiente de homologação.")

        now = timezone.now()
        sample_sources = {
            "mtg-cmd-261-en-nm": {Quote.Source.CARD_KINGDOM, Quote.Source.SCRYFALL},
            "mtg-fdn-play-booster-en": {Quote.Source.CARD_KINGDOM, Quote.Source.TCGCSV},
        }
        failures = []
        for key, expected in sample_sources.items():
            actual = set(Quote.objects.filter(
                item__key=key, observed_at__range=(now - timedelta(days=3), now),
            ).values_list("source", flat=True))
            missing = expected - actual
            if missing:
                failures.append(f"{key} sem {', '.join(sorted(missing))}")

        rates = set(FxRate.objects.filter(
            quoted_at__range=(now - timedelta(days=7), now),
        ).values_list("currency", flat=True))
        if missing_currency := {"USD", "EUR", "JPY"} - rates:
            failures.append(f"PTAX sem {', '.join(sorted(missing_currency))}")
        if failures:
            raise CommandError(" | ".join(failures))
        self.stdout.write(self.style.SUCCESS("Fontes reais verificadas: PTAX USD/EUR/JPY, single e lacrado."))
