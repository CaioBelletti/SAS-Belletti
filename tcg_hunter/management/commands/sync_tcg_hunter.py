from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from tcg_hunter.sync import sync


class Command(BaseCommand):
    help = "Atualiza fontes, PTAX e alertas do Belletti TCG Hunter."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Ignora o intervalo de sincronização.")

    def handle(self, *args, **options):
        if not settings.TCG_HUNTER_ENABLED:
            raise CommandError("TCG Hunter não está habilitado neste ambiente.")
        for source, result in sync(force=options["force"]).items():
            self.stdout.write(f"{source}: {result}")
