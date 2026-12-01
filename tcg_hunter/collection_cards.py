from hashlib import sha256
import json
import time

from django.core.cache import cache
import requests

from .collection_input import number_key
from .providers import SCRYFALL_LOOKUP_COOLDOWN, normalize, session

CARD_COLLECTION = "https://api.scryfall.com/cards/collection"


def card_key(identifier):
    return tuple(sorted(identifier.items()))


def pick_card(identifier, cards):
    if edition := identifier.get("set"):
        cards = [card for card in cards if card.get("set", "").casefold() == edition]
    if number := identifier.get("collector_number"):
        return next((card for card in cards if number_key(card["collector_number"]) == number), None)
    name = normalize(identifier["name"])
    return next((card for card in cards if name in {
        normalize(card["name"]), normalize(card.get("printed_name") or "")
    }), None)


def resolve_cards(entries):
    identifiers = {card_key(entry.identifier): entry.identifier for entry in entries}
    found, pending = {}, []
    failed = False
    for key, identifier in identifiers.items():
        cache_key = "hunter:card-batch:" + sha256(json.dumps(identifier, sort_keys=True).encode()).hexdigest()
        cached = cache.get(cache_key)
        if cached is not None:
            found[key] = cached or None
        else:
            pending.append((key, identifier, cache_key))
    if not pending:
        return found, failed
    if cache.get(SCRYFALL_LOOKUP_COOLDOWN):
        return found, True
    with session() as client:
        for start in range(0, len(pending), 75):
            batch = pending[start:start + 75]
            try:
                if start:
                    time.sleep(0.13)
                with client.post(CARD_COLLECTION, json={"identifiers": [x[1] for x in batch]},
                                 timeout=(2, 3), allow_redirects=False) as reply:
                    if reply.status_code == 429:
                        cache.set(SCRYFALL_LOOKUP_COOLDOWN, True, 900)
                    reply.raise_for_status()
                    if reply.status_code != 200:
                        return found, True
                    cards = [card for card in reply.json()["data"] if "paper" in card.get("games", [])]
                for key, identifier, cache_key in batch:
                    card = pick_card(identifier, cards)
                    found[key] = card
                    cache.set(cache_key, card or {}, 3600 if card else 300)
            except (requests.RequestException, ValueError, KeyError, TypeError):
                failed = True
                break
    return found, failed
