import asyncio
import base64
import logging
import os

import edge_tts
from aiohttp import ClientResponseError
from asgiref.sync import async_to_sync
from edge_tts.network import SSL_CTX

logger = logging.getLogger(__name__)
# Also trust infrastructure-managed system CA certificates (for a configured TLS proxy).
SSL_CTX.load_default_certs()
VOICE = "pt-BR-AntonioNeural"
RATES = {"natural": "-4%", "pausada": "-10%", "dinamica": "+2%"}
MAX_SCENES = 9
MAX_CHARACTERS = 1900
MAX_SCENE_CHARACTERS = 420


class NarrationUnavailable(Exception):
    pass


async def _record(text, rate, slots):
    async with slots:
        try:
            return await _synthesize_scene(text, rate)
        except ClientResponseError as exc:
            # Retry transient gateway failures while respecting rate limits
            # and access denials from the provider.
            if exc.status not in {408, 500, 502, 503, 504}:
                raise
            await asyncio.sleep(.45)
            return await _synthesize_scene(text, rate)


async def _synthesize_scene(text, rate):
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    speech = edge_tts.Communicate(
        text, voice=VOICE, rate=rate, boundary="WordBoundary",
        proxy=proxy, connect_timeout=7, receive_timeout=11,
    )
    audio = bytearray()
    words = []
    async for item in speech.stream():
        if item["type"] == "audio":
            audio.extend(item["data"])
        elif item["type"] == "WordBoundary":
            start = item["offset"] / 10_000_000
            end = start + item["duration"] / 10_000_000
            words.append({"text": item["text"], "start": round(start, 4), "end": round(end, 4)})
    if not words or not audio or len(audio) > 2 * 1024 * 1024:
        raise NarrationUnavailable
    return {"audio": base64.b64encode(audio).decode("ascii"), "words": words}


async def _episode(scenes, rate):
    slots = asyncio.Semaphore(3)
    async with asyncio.timeout(21), asyncio.TaskGroup() as group:
        recordings = [group.create_task(_record(text, rate, slots)) for text in scenes]
    return [recording.result() for recording in recordings]


def narrate(scenes, pace):
    try:
        return async_to_sync(_episode)(scenes, RATES[pace])
    except Exception as exc:
        # The error type is enough to diagnose an unavailable provider without logging scripts.
        causes = getattr(exc, "exceptions", (exc,))
        detail = sorted({
            f"{type(item).__name__}:{item.status}" if isinstance(item, ClientResponseError) else type(item).__name__
            for item in causes
        })
        logger.warning("Studio narration unavailable (%s)", ", ".join(detail))
        raise NarrationUnavailable from exc
