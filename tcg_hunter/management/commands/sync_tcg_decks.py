from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from tcg_hunter.deck_samples import fetch_samples, save_samples
from tcg_hunter.providers import ProviderError, session


class Command(BaseCommand):
    help = "Atualiza a amostra de decks publicados pelo Magic Online."

    def handle(self, *args, **options):
        if not (settings.TCG_HUNTER_ENABLED and settings.TCG_HUNTER_COLLECTIONS):
            raise CommandError("A análise de coleções está desabilitada.")
        try:
            with session() as client:
                samples, errors = fetch_samples(client)
        except ProviderError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"{save_samples(samples)} amostras atualizadas.")
        if errors:
            self.stderr.write("Sem atualização para " + ", ".join(errors))
