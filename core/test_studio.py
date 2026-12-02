from asyncio import Semaphore
from unittest.mock import AsyncMock, patch

from aiohttp import ClientResponseError

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse


from .studio_views import STUDIO_VOICE_SLOT
from .studio_voice import NarrationUnavailable, _record


class StudioUsers:

    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.staff = users.objects.create_user("studio-editor", is_staff=True)
        cls.seller = users.objects.create_user("studio-seller")


class StudioAccessTests(StudioUsers, TestCase):
    @override_settings(BELLETTI_STUDIO_ENABLED=False)
    def test_disabled_environment_keeps_editor_unavailable(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("belletti_studio"), secure=True).status_code, 404)

    @override_settings(BELLETTI_STUDIO_ENABLED=True)
    def test_editor_requires_staff_and_returns_private_page(self):
        url = reverse("belletti_studio")
        self.assertRedirects(self.client.get(url, secure=True), f"{reverse('login')}?next={url}", fetch_redirect_response=False)
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(url, secure=True).status_code, 403)
        self.client.force_login(self.staff)
        response = self.client.get(url, secure=True)
        self.assertContains(response, "Estúdio de Reels")
        self.assertContains(response, f'data-user="{self.staff.pk}"')
        self.assertIn("no-store", response.headers["Cache-Control"])


@override_settings(BELLETTI_STUDIO_ENABLED=True)
class StudioNarrationTests(StudioUsers, TestCase):
    payload = {"scenes": ["O Oráculo entrou.", "A Consulta resolve primeiro."], "pace": "natural"}

    def post(self, payload):
        return self.client.post(reverse("belletti_studio_narration"), payload,
                                content_type="application/json", secure=True)

    def test_voice_requires_staff_and_csrf(self):
        self.assertEqual(self.post(self.payload).status_code, 302)
        self.client.force_login(self.seller)
        self.assertEqual(self.post(self.payload).status_code, 403)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.staff)
        self.assertEqual(protected.post(reverse("belletti_studio_narration"), self.payload,
                                       content_type="application/json", secure=True).status_code, 403)

    def test_invalid_request_does_not_start_synthesis(self):
        self.client.force_login(self.staff)
        with patch("core.studio_voice.narrate") as narrate:
            for invalid in ({}, {"scenes": ["x" * 421], "pace": "natural"},
                            {"scenes": [{}], "pace": "natural"}, {"scenes": ["teste"], "pace": []}):
                self.assertEqual(self.post(invalid).status_code, 400)
            narrate.assert_not_called()

    def test_another_editor_cannot_block_the_second_worker_thread(self):
        self.client.force_login(self.staff)
        cache.set(STUDIO_VOICE_SLOT, True, timeout=24)
        self.addCleanup(cache.delete, STUDIO_VOICE_SLOT)
        with patch("core.studio_voice.narrate") as narrate:
            response = self.post(self.payload)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "24")
        narrate.assert_not_called()

    def test_provider_failure_can_be_retried(self):

        self.client.force_login(self.staff)
        recordings = [{"audio": "AA==", "words": [{"text": "Oráculo", "start": .3, "end": .7}]}] * 2
        with patch("core.studio_voice.narrate", side_effect=[NarrationUnavailable, recordings]) as narrate:
            self.assertEqual(self.post(self.payload).status_code, 503)
            response = self.post(self.payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"recordings": recordings})
        self.assertIn("no-store", response.headers["Cache-Control"])
        narrate.assert_called_with(self.payload["scenes"], "natural")


class StudioVoiceProviderTests(SimpleTestCase):
    async def test_retries_a_temporary_gateway_error_within_the_same_scene(self):
        unavailable = ClientResponseError(None, (), status=502)
        synthesize = AsyncMock(side_effect=[unavailable, {"audio": "fixture"}])
        with patch("core.studio_voice._synthesize_scene", synthesize):
            result = await _record("Oráculo", "-4%", Semaphore(2))
        self.assertEqual(result, {"audio": "fixture"})
        self.assertEqual(synthesize.await_count, 2)

    async def test_honors_provider_rate_limits(self):
        limited = ClientResponseError(None, (), status=429)
        synthesize = AsyncMock(side_effect=limited)
        with patch("core.studio_voice._synthesize_scene", synthesize):
            with self.assertRaises(ClientResponseError):
                await _record("Oráculo", "-4%", Semaphore(2))
        synthesize.assert_awaited_once()
