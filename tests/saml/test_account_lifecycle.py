from unittest.mock import patch

import test_saml_views as saml_views
from allauth.socialaccount.models import SocialAccount
from django.test import override_settings

from files.models import Media
from files.tests import create_media
from identity_providers.models import IdentityProviderAccountLinking
from lti.handlers import provision_lti_user
from lti.models import LTIAccountLinking, LTIPlatform, LTIUserMapping
from migrationservice.models import MigrationService
from migrationservice.tasks import import_panopto_user, import_user
from migrationservice.tests.fakes import FakeProvider
from saml_auth.custom.provider import CustomSAMLProvider
from users.models import User


def kaltura_service(**options):
    connection = {"service_url": "https://kaltura.example.edu", "partner_id": "342", "app_token_id": "atok", "app_token": "x"}
    return MigrationService.objects.create(name="Kaltura", provider="kaltura", connection=connection, options={"create_users": True, **options})


def panopto_service(**options):
    connection = {"service_url": "https://org.cloud.panopto.eu", "client_id": "client", "client_secret": "secret", "username": "service@example.edu", "password": "pw"}
    return MigrationService.objects.create(name="Panopto", provider="panopto", connection=connection, options={"create_users": True, **options})


def lms(**linking):
    return LTIPlatform.objects.create(
        name="Moodle",
        platform_id="https://lms.example.com",
        client_id="mediacms-client",
        auth_login_url="https://lms.example.com/auth",
        auth_token_url="https://lms.example.com/token",
        key_set_url="https://lms.example.com/certs",
        deployment_ids=["deployment-1"],
        account_linking=LTIAccountLinking.objects.create(name="Moodle", **linking),
    )


@override_settings(SOCIALACCOUNT_ADAPTER="saml_auth.adapter.SAMLAccountAdapter")
class AccountLifecycleTest(saml_views.SAMLViewsTestCase):
    post_acs = saml_views.ACSFlowTest.post_acs
    finish = saml_views.ACSFlowTest.finish

    def setUp(self):
        super().setUp()
        self.source = FakeProvider()

    def link_saml_by(self, match_by):
        IdentityProviderAccountLinking.objects.create(identity_provider=self.app, account_match_by=match_by)

    def saml_login(self, uid, email):
        with patch.object(CustomSAMLProvider, "unstash_redirect_state", return_value={"process": "login"}):
            response = self.finish(saml_views.fake_auth(attributes={"uid": [uid], "mail": [email]}))
        self.assertEqual(response.status_code, 302)
        self.client.logout()
        return SocialAccount.objects.get(provider=self.app.provider_id, uid=uid).user

    def kaltura_user(self, source_id, email):
        self.source.users[source_id] = {"id": source_id, "email": email, "fullName": "", "screenName": "", "roleName": "viewerRole"}

    def test_kaltura_import_then_saml_login_then_lti_launch_share_one_account(self):
        self.kaltura_user("JDoe@au.dk", "jdoe@au.dk")
        migrated = import_user(kaltura_service(), self.source, "JDoe@au.dk")
        media = create_media(migrated)
        self.link_saml_by("username")
        platform = lms(account_match_by="username", username_claim="email")

        self.assertEqual(self.saml_login("JDoe@au.dk", "jdoe@au.dk"), migrated)
        self.assertEqual(provision_lti_user(platform, {"sub": "moodle-17", "email": "JDoe@AU.dk"}), migrated)

        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Media.objects.get(pk=media.pk).user, migrated)
        self.assertTrue(LTIUserMapping.objects.filter(lti_user_id="moodle-17", user=migrated).exists())

    def test_panopto_import_then_lti_launch_then_saml_login_share_one_account(self):
        self.source.users["u1"] = {"id": "u1", "username": "jdoe", "email": "jdoe@uni.dk", "fullName": "J Doe", "roleName": "None"}
        migrated = import_panopto_user(panopto_service(), self.source, "u1")
        media = create_media(migrated)
        self.link_saml_by("email")

        self.assertEqual(provision_lti_user(lms(account_match_by="email"), {"sub": "moodle-17", "email": "jdoe@uni.dk"}), migrated)
        self.assertEqual(self.saml_login("jdoe-uid", "jdoe@uni.dk"), migrated)

        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Media.objects.get(pk=media.pk).user, migrated)

    def test_two_source_users_sharing_an_email_keep_their_accounts_and_media(self):
        self.kaltura_user("jdoe", "jdoe@au.dk")
        self.kaltura_user("69501", "jdoe@au.dk")
        service = kaltura_service()
        first = import_user(service, self.source, "jdoe")
        second = import_user(service, self.source, "69501")
        first_media, second_media = create_media(first), create_media(second)
        self.link_saml_by("email")

        self.assertEqual(self.saml_login("jdoe", "jdoe@au.dk"), first)

        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(second.email, "69501@email-conflict.invalid")
        self.assertEqual(Media.objects.get(pk=first_media.pk).user, first)
        self.assertEqual(Media.objects.get(pk=second_media.pk).user, second)

    def test_a_repeated_migration_after_logins_keeps_the_account(self):
        self.kaltura_user("jdoe", "jdoe@au.dk")
        service = kaltura_service()
        migrated = import_user(service, self.source, "jdoe")
        self.link_saml_by("username")
        self.saml_login("jdoe", "jdoe@au.dk")
        provision_lti_user(lms(account_match_by="email"), {"sub": "moodle-17", "email": "jdoe@au.dk"})

        self.assertEqual(import_user(service, self.source, "jdoe"), migrated)
        self.assertEqual(import_user(kaltura_service(), self.source, "jdoe"), migrated)
        self.assertEqual(User.objects.count(), 1)

    def test_every_source_turns_an_identifier_into_the_same_username(self):
        platform = lms(account_match_by="username", username_claim="sub", username_lowercase=False)
        for raw, expected in (("john smith", "john_smith"), ("john+lab", "john_lab"), ("john--smith", "john--smith"), ("john@au.dk", "john@au.dk")):
            with self.subTest(raw=raw):
                self.kaltura_user(raw, "")
                migrated = import_user(kaltura_service(match_users_by_username=True), self.source, raw)
                self.assertEqual(migrated.username, expected)
                self.assertEqual(platform.account_linking.username_from_claims({"sub": raw}), expected)
                self.assertEqual(provision_lti_user(platform, {"sub": raw}), migrated)
