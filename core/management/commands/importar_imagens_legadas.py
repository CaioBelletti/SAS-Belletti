from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS

from core.media_migration import copiar_imagens


class Command(BaseCommand):
    help = "Copia novamente fotos antigas disponíveis para o armazenamento persistente."

    def handle(self, *args, **options):
        if not settings.BELLETTI_MEDIA_PERSISTENTE:
            raise CommandError("Ative BELLETTI_MEDIA_PERSISTENTE antes de importar.")
        resumo = copiar_imagens(apps, DEFAULT_DB_ALIAS, origem=settings.BELLETTI_MEDIA_ORIGEM_LEGADA)
        self.stdout.write("MEDIA_PERSISTENTE " + " ".join(f"{chave}={valor}" for chave, valor in resumo.items()))
