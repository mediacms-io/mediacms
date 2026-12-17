import threading
from unittest import mock

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialApp, SocialLogin
from django.db import connection
from django.test import RequestFactory, TransactionTestCase
from lti_testkit import create_account_linking, create_platform, launch_claims

from identity_providers.models import IdentityProviderAccountLinking
from lti.handlers import provision_lti_user
from lti.models import LTIUserMapping
from saml_auth.adapter import link_or_prepare_account
from users.models import User


def race(first, second):
    """Run two first logins, holding the first one between picking the account and linking it.

    Without a lock the second links the same account in the meantime. With it, the second
    waits for the first to commit and then finds the account taken.
    """
    picked, release = threading.Event(), threading.Event()
    original = User.account_to_link
    results = {}

    def pausing(policy, email, username, linked):
        user = original(policy, email, username, linked)
        if threading.current_thread().name == "first":
            picked.set()
            release.wait(5)
        return user

    def run(name, login):
        try:
            results[name] = login()
        except Exception as exc:  # noqa: BLE001 - reported by the test instead of lost in the thread
            results[name] = exc
        finally:
            connection.close()

    with mock.patch.object(User, "account_to_link", pausing):
        first_thread = threading.Thread(target=run, args=("first", first), name="first")
        first_thread.start()
        assert picked.wait(5)
        second_thread = threading.Thread(target=run, args=("second", second), name="second")
        second_thread.start()
        second_thread.join(1)
        release.set()
        first_thread.join(5)
        second_thread.join(5)
    return results


def passwordless(username, email):
    user = User.objects.create(username=username, email=email)
    user.set_unusable_password()
    user.save()
    return user


class AccountLinkingRaceTest(TransactionTestCase):
    def test_two_concurrent_lti_launches_link_one_account(self):
        existing = passwordless("ana", "ana@example.org")
        platform = create_platform(account_linking=create_account_linking())

        results = race(
            lambda: provision_lti_user(platform, launch_claims(sub="sub-first", email="ana@example.org")),
            lambda: provision_lti_user(platform, launch_claims(sub="sub-second", email="ana@example.org")),
        )

        self.assertEqual(results["first"], existing)
        self.assertIsInstance(results["second"], User)
        self.assertNotEqual(results["second"], existing)
        self.assertEqual(LTIUserMapping.objects.filter(user=existing).count(), 1)

    def test_two_concurrent_saml_logins_link_one_account(self):
        existing = passwordless("ana", "ana@example.org")
        app = SocialApp.objects.create(provider="saml", provider_id="race-idp", name="race", client_id="race")
        IdentityProviderAccountLinking.objects.create(identity_provider=app, account_match_by="email")

        def login(uid):
            sociallogin = SocialLogin(
                user=User(username=uid, email="ana@example.org"),
                account=SocialAccount(provider=app.provider_id, uid=uid),
                email_addresses=[EmailAddress(email="ana@example.org", verified=True, primary=True)],
            )
            sociallogin.data = {}
            with mock.patch("allauth.socialaccount.models.get_adapter"):
                link_or_prepare_account(RequestFactory().get("/"), sociallogin)
            return sociallogin

        results = race(lambda: login("uid-first"), lambda: login("uid-second"))

        self.assertEqual(results["first"].user, existing)
        self.assertIsInstance(results["second"], SocialLogin)
        self.assertIsNone(results["second"].user.pk)
        self.assertEqual(SocialAccount.objects.filter(user=existing).count(), 1)
