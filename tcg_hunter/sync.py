from datetime import timedelta
import csv
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection
from django.utils import timezone
import ijson
import requests

from . import providers
from .deck_samples import fetch_samples, save_samples
from .imports import fetch_feed, save_observations
from .models import FxRate, Item, Quote, SyncState
from .ranking import refresh_alerts

logger = logging.getLogger(__name__)
LOCK_ID = 841_372_594
DAILY = timedelta(hours=23)
HOURLY = timedelta(hours=1)
WORKER_HEARTBEAT = "Agendador"
MANUAL_REQUEST = "_solicitar"
MANUAL_SOURCES = {"PTAX", "LigaMagic", "Ofertas externas"}
REQUEST_INTERVAL = timedelta(minutes=10)


def request_refresh():
    now = timezone.now()
    _, created = SyncState.objects.get_or_create(source=MANUAL_REQUEST, defaults={"last_attempt": now})
    return bool(created or SyncState.objects.filter(
        source=MANUAL_REQUEST, last_attempt__lte=now - REQUEST_INTERVAL,
    ).update(last_attempt=now))


def sync(force=False, *, scheduled=False):
    # Advisory lock spans all sources and releases on connection exit.
    if connection.vendor != "postgresql":
        return run_sources(force, scheduled=scheduled)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
        if not cursor.fetchone()[0]:
            return {}
        try:
            return run_sources(force, scheduled=scheduled)
        finally:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])


def run_sources(force, *, scheduled):
    now = timezone.now()
    items = list(Item.objects.filter(active=True))
    states = {state.source: state for state in SyncState.objects.all()}
    result = {}
    request = states.get(MANUAL_REQUEST)

    def step(name, cadence, fetch, persist):
        state = states.get(name)
        if state and state.failed:
            cadence = min(cadence, HOURLY)
        requested = name in MANUAL_SOURCES and request and (
            state is None or request.last_attempt > state.last_attempt
        )
        if not (force or requested) and state and now - state.last_attempt < cadence:
            return
        last_success = state.last_success if state else None
        errors = []
        try:
            rows, errors = fetch()
            count = persist(rows)
            message = f"{count} novas observações"
            if errors:
                message += f". Sem atualização para {', '.join(errors[:5])}"
        except (
            providers.ProviderError, requests.RequestException, ijson.JSONError,
            ValidationError, csv.Error, ValueError, KeyError, TypeError,
        ) as exc:
            errors = [type(exc).__name__]
            message = str(exc) if isinstance(exc, providers.ProviderError) else f"Falha ao ler ou validar a fonte ({errors[0]})."
        SyncState.objects.update_or_create(source=name, defaults={
            "last_attempt": now, "last_success": last_success if errors else now,
            "message": message[:240], "failed": bool(errors),
        })
        (logger.warning if errors else logger.info)("Hunter %s: %s", name, message[:240])
        result[name] = message

    def persist_fx(rows):
        count = 0
        for currency, stamp, rate in rows:
            if stamp <= now:
                count += FxRate.objects.get_or_create(currency=currency, quoted_at=stamp, defaults={"rate": rate})[1]
        return count

    with providers.session() as client:
        step("PTAX", timedelta(hours=6), lambda: providers.ptax(client), persist_fx)
        if settings.TCG_HUNTER_COLLECTIONS:
            step("Magic Online", DAILY, lambda: fetch_samples(client), save_samples)
        if any(i.scryfall_id for i in items):
            step("Scryfall", DAILY, lambda: providers.scryfall(client, items, now), save_observations)
        if any(all(i.tcg_ids) for i in items):
            step("TCGCSV", DAILY, lambda: providers.tcgcsv(client, items), save_observations)
        if any(i.scryfall_id for i in items):
            step("Card Kingdom singles", DAILY, lambda: providers.card_kingdom(client, items, Item.Kind.SINGLE), save_observations)
        if any(i.cardkingdom_sealed_id for i in items):
            step("Card Kingdom lacrados", DAILY, lambda: providers.card_kingdom(client, items, Item.Kind.SEALED), save_observations)
        for name, source, url, token in (
            ("LigaMagic", Quote.Source.LIGA, settings.TCG_HUNTER_LIGA_FEED_URL, settings.TCG_HUNTER_LIGA_FEED_TOKEN),
            ("Ofertas externas", Quote.Source.INTERNATIONAL, settings.TCG_HUNTER_OFFERS_FEED_URL, settings.TCG_HUNTER_OFFERS_FEED_TOKEN),
        ):
            if url:
                step(name, HOURLY, lambda: (fetch_feed(client, url, token, source), []), save_observations)
    result["Alertas"] = refresh_alerts()
    if scheduled:
        SyncState.objects.update_or_create(source=WORKER_HEARTBEAT, defaults={
            "last_attempt": now, "last_success": now,
        })
    return result
