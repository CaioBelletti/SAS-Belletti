from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


class StudioAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.staff = users.objects.create_user("studio-editor", is_staff=True)
        cls.seller = users.objects.create_user("studio-seller")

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
