from allauth.socialaccount.models import SocialApp
from django.contrib.sites.models import Site
from django.test import TestCase, override_settings

UNCONFIGURED_PATHS = [
    "/accounts/google/login/",
    "/accounts/google/login/callback/",
    "/accounts/github/login/",
    "/accounts/github/login/callback/",
    "/accounts/facebook/login/",
    "/accounts/facebook/login/callback/",
    "/accounts/oidc/example/login/",
    "/accounts/oidc/example/login/callback/",
]


@override_settings(SECURE_SSL_REDIRECT=False)
class UnconfiguredSocialProviderTest(TestCase):
    def test_login_and_callback_return_404_when_no_app_is_configured(self):
        for path in UNCONFIGURED_PATHS:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_configured_providers_still_start_the_login(self):
        site = Site.objects.get_current()
        for provider in ("google", "github", "facebook"):
            app = SocialApp.objects.create(provider=provider, name=provider, client_id=f"{provider}-id", secret="not-a-real-secret")
            app.sites.add(site)
            with self.subTest(provider=provider):
                response = self.client.get(f"/accounts/{provider}/login/")
                self.assertIn(response.status_code, (200, 302))
