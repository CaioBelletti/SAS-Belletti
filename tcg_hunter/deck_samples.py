from collections import Counter
from datetime import date, timedelta
from html.parser import HTMLParser
import json
import re

from django.utils import timezone
import requests

from .models import DeckSample
from .providers import ProviderError, normalize, response

MTGO_BASE = "https://www.mtgo.com"
FORMATS = {
    "pauper": "Pauper", "modern": "Modern", "pioneer": "Pioneer",
    "standard": "Standard", "legacy": "Legacy", "duel-commander": "Duel Commander",
}
EVENT_PATH = re.compile(r"/decklist/([a-z0-9-]+)-(\d{4}-\d{2}-\d{2})[a-z0-9-]*\Z")
DATA_MARKER = re.compile(r"window\.MTGO\.decklists\.data\s*=\s*")


class EventLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and (href := dict(attrs).get("href")) and EVENT_PATH.fullmatch(href):
            self.links.append(href)


def official_events(html, today):
    parser = EventLinks()
    parser.feed(html)
    samples = {}
    for path in parser.links:
        slug, raw_date = EVENT_PATH.fullmatch(path).groups()
        try:
            stamp = date.fromisoformat(raw_date)
        except ValueError:
            continue
        if not today - timedelta(days=30) <= stamp <= today + timedelta(days=1):
            continue
        for key in FORMATS:
            if slug.startswith(key + "-") and (key not in samples or stamp > samples[key][1]):
                samples[key] = (path, stamp)
    return samples


def parse_event(html, event_date, source):
    marker = DATA_MARKER.search(html)
    if not marker:
        raise ProviderError("A página do MTGO não contém listas publicadas.")
    data, _ = json.JSONDecoder().raw_decode(html[marker.end():])
    count, usage = 0, Counter()
    for deck in data["decklists"]:
        entries = deck.get("main_deck") or []
        if not entries:
            continue
        names = {
            normalize(row["card_attributes"]["card_name"])
            for row in entries + (deck.get("sideboard") or [])
            if (row.get("card_attributes") or {}).get("card_name")
        }
        if names:
            count += 1
            usage.update(names)
    if not count:
        raise ProviderError("A página do MTGO ainda não publicou decks.")
    return {
        "event_name": (data.get("description") or data["name"])[:160], "event_date": event_date, "source_url": source,
        "deck_count": count, "usage": dict(usage),
    }


def fetch_samples(client):
    with response(client, MTGO_BASE + "/decklists", headers={"Accept": "text/html"}) as page:
        events = official_events(page.text, timezone.localdate())
    if not events:
        raise ProviderError("O índice do MTGO não apresentou eventos recentes.")
    current = dict(DeckSample.objects.values_list("format", "source_url"))
    rows, errors = [], []
    for key, (path, stamp) in events.items():
        source = MTGO_BASE + path
        if current.get(key) == source:
            continue
        try:
            with response(client, source, headers={"Accept": "text/html"}) as page:
                rows.append((key, parse_event(page.text, stamp, source)))
        except (ProviderError, requests.RequestException, ValueError, KeyError, TypeError):
            errors.append(FORMATS[key])
    return rows, errors


def save_samples(rows):
    for key, fields in rows:
        DeckSample.objects.update_or_create(format=key, defaults=fields)
    return len(rows)


def usage_for(name, samples):
    key = normalize(name)
    return [
        (FORMATS[sample.format], sample.usage[key], sample.deck_count, sample.event_date, sample.source_url)
        for sample in samples if sample.format in FORMATS and key in sample.usage
    ]
