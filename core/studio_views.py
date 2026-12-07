import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from . import studio_voice

STUDIO_VOICE_SLOT = "belletti-studio-voice-in-flight"


def studio_navigation(request):
    return {"studio_visible": settings.BELLETTI_STUDIO_ENABLED and request.user.is_staff}


def _require_staff(request):
    if not settings.BELLETTI_STUDIO_ENABLED:
        raise Http404
    if not request.user.is_staff:
        raise PermissionDenied


@never_cache
@require_safe
@login_required
def studio(request):
    _require_staff(request)
    return render(request, "studio/editor.html")


@never_cache
@require_POST
@login_required
def studio_narration(request):
    _require_staff(request)
    if request.content_type != "application/json":
        return JsonResponse({"error": "Envie o roteiro em JSON."}, status=415)
    try:
        if len(request.body) > 20_000:
            raise RequestDataTooBig
        payload = json.loads(request.body)
    except RequestDataTooBig:
        return JsonResponse({"error": "O roteiro excede o tamanho permitido."}, status=413)
    except (ValueError, UnicodeError):
        return JsonResponse({"error": "O roteiro recebido é inválido."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "O roteiro recebido é inválido."}, status=400)
    scenes = payload.get("scenes")
    pace = payload.get("pace")
    if (
        not isinstance(scenes, list) or not 1 <= len(scenes) <= studio_voice.MAX_SCENES
        or any(not isinstance(scene, str) or not scene.strip()
               or len(scene) > studio_voice.MAX_SCENE_CHARACTERS for scene in scenes)
        or sum(map(len, scenes)) > studio_voice.MAX_CHARACTERS
        or not isinstance(pace, str) or pace not in studio_voice.RATES
    ):
        return JsonResponse({"error": "Revise as cenas e o tamanho do roteiro."}, status=400)

    if not cache.add(STUDIO_VOICE_SLOT, True, timeout=24):
        return JsonResponse(
            {"error": "O Estúdio está gerando outra narração. Tente em instantes."},
            status=429, headers={"Retry-After": "24"},
        )
    try:
        recordings = studio_voice.narrate([scene.strip() for scene in scenes], pace)
    except studio_voice.NarrationUnavailable:
        return JsonResponse({
            "error": "A voz está temporariamente indisponível. Tente novamente ou use áudios gravados.",
        }, status=503)
    finally:
        cache.delete(STUDIO_VOICE_SLOT)
    return JsonResponse({"recordings": recordings})
