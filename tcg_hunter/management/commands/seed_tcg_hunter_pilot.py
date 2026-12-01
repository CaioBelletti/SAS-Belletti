from os import environ
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from tcg_hunter.models import Item


class Command(BaseCommand):
    help = "Registra dois produtos comerciais verificáveis para o piloto de homologação, sem preços iniciais."

    def handle(self, *args, **options):
        if not settings.TCG_HUNTER_ENABLED or environ.get("BELLETTI_HOMOLOGACAO") != "1":
            raise CommandError("Este cadastro piloto exige ambiente de homologação com Hunter habilitado.")
        samples = {
            "mtg-cmd-261-en-nm": {
                "name": "Sol Ring", "kind": Item.Kind.SINGLE, "edition": "CMD",
                "collector_number": "261", "language": "en", "condition": "Near Mint",
                "scryfall_id": UUID("71357a3d-9a9f-4ec6-8e01-1966b220206c"),
            },
            "mtg-fdn-play-booster-en": {
                "name": "Foundations Play Booster Pack", "kind": Item.Kind.SEALED, "edition": "FDN",
                "language": "en", "condition": "Lacrado", "cardkingdom_sealed_id": 304701,
                "tcg_category": 1, "tcg_group": 23556, "tcg_product": 562116,
                "tcg_name": "Magic: The Gathering Foundations - Play Booster Pack",
            },
        }
        for key, evidence in samples.items():
            item, created = Item.objects.get_or_create(key=key, defaults=evidence)
            if created:
                self.stdout.write(f"Monitoramento criado: {item.key}")
