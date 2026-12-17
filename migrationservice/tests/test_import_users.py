import threading
from unittest import mock

from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase

from files.tests import create_account
from migrationservice.models import MigrationRecord, MigrationService
from migrationservice.providers import get_provider_class
from migrationservice.tasks import (
    claim_key,
    claiming,
    import_media_entry,
    import_user,
    resolve_owner,
)
from migrationservice.tests.fakes import FakeProvider
from users.models import User


def make_service(**options):
    return MigrationService.objects.create(
        name="Kaltura production",
        provider="kaltura",
        connection={"service_url": "https://kaltura.example.edu", "partner_id": "342", "app_token_id": "atok", "app_token": "x"},
        options=options,
    )


class TestImportUser(TestCase):
    def setUp(self):
        self.service = make_service(create_users=True)
        self.provider = FakeProvider()
        self.provider.users = {
            "jdoe": {"id": "jdoe", "email": "jdoe@example.edu", "fullName": "J Doe", "screenName": "jdoe", "roleName": "adminRole"},
            "cn=Ann Smith,ou=staff": {"id": "cn=Ann Smith,ou=staff", "email": "", "fullName": "Ann Smith", "screenName": "", "roleName": "viewerRole"},
        }

    def test_creates_a_user_and_a_record(self):
        user = import_user(self.service, self.provider, "jdoe")
        self.assertEqual(user.email, "jdoe@example.edu")
        self.assertEqual(user.name, "J Doe")
        record = MigrationRecord.objects.get(service=self.service, object_type="user", source_id="jdoe")
        self.assertEqual(record.status, "success")
        self.assertEqual(record.target_id, user.id)

    def test_applies_the_mapped_role(self):
        user = import_user(self.service, self.provider, "jdoe")
        user.refresh_from_db()
        self.assertTrue(user.advancedUser)
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_staff)

    def test_a_plain_role_leaves_permissions_untouched(self):
        user = import_user(self.service, self.provider, "cn=Ann Smith,ou=staff")
        user.refresh_from_db()
        self.assertFalse(user.advancedUser)
        self.assertFalse(user.is_editor)
        self.assertFalse(user.is_manager)

    def test_invalid_characters_are_sanitised_out_of_the_username(self):
        user = import_user(self.service, self.provider, "cn=Ann Smith,ou=staff")
        self.assertEqual(user.username, "cn-Ann-Smith-ou-staff")

    def test_an_existing_user_is_linked_by_email_not_duplicated(self):
        existing = create_account(email="jdoe@example.edu")
        user = import_user(self.service, self.provider, "jdoe")
        self.assertEqual(user.id, existing.id)
        self.assertEqual(User.objects.filter(email="jdoe@example.edu").count(), 1)

    def test_a_username_collision_gets_a_suffix(self):
        create_account(username="jdoe", email="someone.else@example.edu")
        self.provider.users["jdoe"]["email"] = ""
        user = import_user(self.service, self.provider, "jdoe")
        self.assertEqual(user.username, "jdoe-2")

    def test_importing_twice_returns_the_same_user(self):
        first = import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "jdoe")
        self.assertEqual(first.id, second.id)
        self.assertEqual(User.objects.filter(email="jdoe@example.edu").count(), 1)

    def test_a_linked_pre_existing_account_does_not_get_a_kaltura_role(self):
        existing = create_account(email="jdoe@example.edu")
        self.provider.users["jdoe"]["roleName"] = "partnerAdminRole"

        user = import_user(self.service, self.provider, "jdoe")

        self.assertEqual(user.id, existing.id)
        user.refresh_from_db()
        self.assertFalse(user.is_manager)

    def test_linking_to_an_existing_user_never_strips_their_privileges(self):
        # set_role_from_mapping resets every permission flag on an unmapped value
        existing = create_account(email="jdoe@example.edu")
        existing.advancedUser = True
        existing.is_editor = True
        existing.save()

        self.provider.users["jdoe"]["roleName"] = "someUnmappedRole"
        user = import_user(self.service, self.provider, "jdoe")

        self.assertEqual(user.id, existing.id)
        user.refresh_from_db()
        self.assertTrue(user.advancedUser)
        self.assertTrue(user.is_editor)

    def test_importing_a_user_does_not_email_the_admins(self):
        with mock.patch("users.models.EmailMessage") as email:
            import_user(self.service, self.provider, "jdoe")
        email.assert_not_called()

    def test_an_import_never_grants_superuser_or_staff(self):
        for role in ["viewerRole", "adminRole", "unmoderatedAdminRole", "partnerAdminRole"]:
            self.provider.users["jdoe"]["roleName"] = role
            User.objects.filter(email="jdoe@example.edu").delete()
            MigrationRecord.objects.filter(service=self.service, object_type="user").delete()
            user = import_user(self.service, self.provider, "jdoe")
            user.refresh_from_db()
            self.assertFalse(user.is_superuser, f"{role} granted is_superuser")
            self.assertFalse(user.is_staff, f"{role} granted is_staff")

    def test_two_emailless_source_users_do_not_share_one_account(self):
        # "a!user" and "a#user" both sanitise to "a-user", while "a.user" / "a=user" do not
        # collide because "." is a permitted username character
        self.provider.users["a!user"] = {
            "id": "a!user",
            "email": "",
            "fullName": "A User",
            "screenName": "",
            "roleName": "",
        }
        self.provider.users["a#user"] = {
            "id": "a#user",
            "email": "",
            "fullName": "Different Person",
            "screenName": "",
            "roleName": "",
        }
        first = import_user(self.service, self.provider, "a!user")
        second = import_user(self.service, self.provider, "a#user")
        self.assertNotEqual(first.id, second.id)

    def merging(self):
        self.service.options = {**self.service.options, "merge_users_sharing_email": True}
        self.service.save(update_fields=["options"])

    def test_a_second_source_user_sharing_an_email_gets_an_account_of_its_own_by_default(self):
        self.provider.users["jdoe"]["roleName"] = "viewerRole"
        self.provider.users["69501"] = {"id": "69501", "email": "JDoe@example.edu", "fullName": "", "screenName": "", "roleName": ""}
        first = import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "69501")

        self.assertNotEqual(first.id, second.id)
        self.assertEqual((second.username, second.email), ("69501", "69501@email-conflict.invalid"))
        self.service.refresh_from_db()
        self.assertIn("user 69501: JDoe@example.edu already belongs to jdoe, created 69501 as 69501@email-conflict.invalid", self.service.log)

    def test_a_pre_existing_account_goes_to_the_first_sharer_only_by_default(self):
        existing = create_account(email="jdoe@example.edu")
        self.provider.users["jdoe"]["roleName"] = "viewerRole"
        self.provider.users["69501"] = {"id": "69501", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": ""}
        self.assertEqual(import_user(self.service, self.provider, "jdoe").id, existing.id)
        self.assertNotEqual(import_user(self.service, self.provider, "69501").id, existing.id)

    def test_two_source_users_sharing_an_email_share_one_account_when_merging(self):
        self.merging()
        self.provider.users["jdoe"]["roleName"] = "viewerRole"
        self.provider.users["69501"] = {"id": "69501", "email": "JDoe@example.edu", "fullName": "J Doe (LMS)", "screenName": "", "roleName": ""}
        first = import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "69501")

        self.assertEqual(first.id, second.id)
        self.assertEqual(MigrationRecord.objects.get(service=self.service, object_type="user", source_id="69501").target_id, first.id)
        self.service.refresh_from_db()
        self.assertIn("user 69501: shares JDoe@example.edu with another source user, linked to jdoe", self.service.log)

    def test_a_django_staff_account_is_not_merged_with_a_sharer(self):
        self.merging()
        self.provider.users["69501"] = {"id": "69501", "email": "JDoe@example.edu", "fullName": "", "screenName": "", "roleName": ""}
        first = import_user(self.service, self.provider, "jdoe")
        User.objects.filter(pk=first.pk).update(is_staff=True)
        second = import_user(self.service, self.provider, "69501")
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(second.email, "69501@email-conflict.invalid")

    def test_a_staff_sharer_gets_an_account_of_its_own(self):
        self.merging()
        self.provider.users["jdoe"]["roleName"] = "viewerRole"
        self.provider.users["69501"] = {"id": "69501", "email": "JDoe@example.edu", "fullName": "", "screenName": "", "roleName": "Manager (KMC)"}
        first = import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "69501")

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(second.email, "69501@email-conflict.invalid")
        self.assertTrue(second.is_superuser)
        self.service.refresh_from_db()
        self.assertIn("user 69501: JDoe@example.edu already belongs to jdoe, created 69501 as 69501@email-conflict.invalid", self.service.log)

    def test_a_sharer_of_a_staff_account_gets_an_account_of_its_own(self):
        self.merging()
        self.provider.users["jdoe"]["roleName"] = "Manager (KMC)"
        self.provider.users["69501"] = {"id": "69501", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": ""}
        first = import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "69501")

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(second.email, "69501@email-conflict.invalid")
        self.assertFalse(second.is_superuser or second.is_manager or second.is_editor)

    def test_a_split_account_is_reused_on_the_next_import(self):
        self.provider.users["69501"] = {"id": "69501", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": "Manager (KMC)"}
        import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "69501")
        again = import_user(self.service, self.provider, "69501")
        self.assertEqual(again.id, second.id)
        self.assertEqual(User.objects.filter(email__endswith="@email-conflict.invalid").count(), 1)

    def test_a_merged_account_keeps_the_role_of_the_first(self):
        self.merging()
        self.provider.users["jdoe"]["roleName"] = "viewerRole"
        self.provider.users["admin-jdoe"] = {"id": "admin-jdoe", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": "adminRole"}
        import_user(self.service, self.provider, "jdoe")
        merged = import_user(self.service, self.provider, "admin-jdoe")
        merged.refresh_from_db()
        self.assertFalse(merged.advancedUser)

    def test_conflict_addresses_stay_unique(self):
        create_account(username="taken", email="69501@email-conflict.invalid")
        self.provider.users["69501"] = {"id": "69501", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": "Manager (KMC)"}
        import_user(self.service, self.provider, "jdoe")
        self.assertEqual(import_user(self.service, self.provider, "69501").email, "69501-2@email-conflict.invalid")

    def test_a_pre_existing_account_is_shared_by_every_sharer_when_merging(self):
        self.merging()
        existing = create_account(email="jdoe@example.edu")
        self.provider.users["jdoe"]["roleName"] = "viewerRole"
        self.provider.users["69501"] = {"id": "69501", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": ""}
        self.assertEqual(import_user(self.service, self.provider, "jdoe").id, existing.id)
        self.assertEqual(import_user(self.service, self.provider, "69501").id, existing.id)


class TestAmbiguousMatches(TestCase):
    def setUp(self):
        self.service = make_service(create_users=True)
        self.provider = FakeProvider()
        self.provider.users = {"jdoe": {"id": "jdoe", "email": "jdoe@example.edu", "fullName": "", "screenName": "", "roleName": "viewerRole"}}

    def test_an_email_two_accounts_hold_links_neither(self):
        first = User.objects.create(username="jdoe.one", email="JDoe@example.edu")
        second = User.objects.create(username="jdoe.two", email="jdoe@example.edu")
        user = import_user(self.service, self.provider, "jdoe")
        self.assertNotIn(user.id, (first.id, second.id))
        self.assertEqual((user.username, user.email), ("jdoe", "jdoe@email-conflict.invalid"))

    def test_a_username_two_accounts_hold_links_neither(self):
        self.provider.users["jdoe"]["email"] = ""
        accounts = {User.objects.create(username="JDoe", email="").id, User.objects.create(username="jdoe", email="").id}
        user = import_user(self.service, self.provider, "jdoe")
        self.assertNotIn(user.id, accounts)
        self.assertEqual(user.username, "jdoe-2")

    def test_matching_by_username_links_neither_of_two_case_variants(self):
        self.service.options = {**self.service.options, "match_users_by_username": True}
        self.service.save(update_fields=["options"])
        accounts = {User.objects.create(username="JDoe", email="a@example.edu").id, User.objects.create(username="jdoe", email="b@example.edu").id}
        user = import_user(self.service, self.provider, "jdoe")
        self.assertNotIn(user.id, accounts)
        self.assertEqual((user.username, user.email), ("jdoe-2", "jdoe@example.edu"))


class TestMatchUsersByUsername(TestCase):
    def setUp(self):
        self.service = make_service(create_users=True, match_users_by_username=True)
        self.provider = FakeProvider()
        self.provider.users = {
            "jdoe": {"id": "jdoe", "email": "jdoe@example.edu", "fullName": "J Doe", "screenName": "", "roleName": "viewerRole"},
            "69501": {"id": "69501", "email": "JDoe@example.edu", "fullName": "J Doe (LMS)", "screenName": "", "roleName": "viewerRole"},
        }

    def test_source_users_sharing_an_email_keep_their_own_accounts(self):
        first = import_user(self.service, self.provider, "jdoe")
        second = import_user(self.service, self.provider, "69501")
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(first.email, "jdoe@example.edu")
        self.assertEqual(second.username, "69501")
        self.assertEqual(second.email, "69501@email-conflict.invalid")
        self.service.refresh_from_db()
        self.assertIn("user 69501: JDoe@example.edu already belongs to jdoe, created 69501 as 69501@email-conflict.invalid", self.service.log)

    def test_an_existing_account_is_linked_by_username_whatever_its_email(self):
        existing = create_account(username="JDOE", email="someone.else@example.edu")
        self.assertEqual(import_user(self.service, self.provider, "jdoe").id, existing.id)
        self.assertEqual(import_user(self.service, self.provider, "jdoe").id, existing.id)

    def test_an_account_holding_the_email_under_another_username_is_not_linked(self):
        existing = create_account(username="john", email="jdoe@example.edu")
        user = import_user(self.service, self.provider, "jdoe")
        self.assertNotEqual(user.id, existing.id)
        self.assertEqual((user.username, user.email), ("jdoe", "jdoe@email-conflict.invalid"))

    def test_a_staff_account_with_the_username_is_not_linked(self):
        for flags in ({"is_superuser": True}, {"is_staff": True}):
            with self.subTest(flags=flags):
                MigrationRecord.objects.all().delete()
                User.objects.all().delete()
                admin = User.objects.create(username="jdoe", email="admin@example.edu", **flags)
                user = import_user(self.service, self.provider, "jdoe")
                self.assertNotEqual(user.id, admin.id)
                self.assertEqual((user.username, user.email), ("jdoe-2", "jdoe@example.edu"))
                self.assertFalse(user.is_superuser or user.is_staff)


def lock_is_free(email):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [claim_key(email)])
        return cursor.fetchone()[0]


class TestClaiming(TransactionTestCase):
    def test_an_email_is_claimed_by_one_import_at_a_time(self):
        held, release = threading.Event(), threading.Event()

        def first_import():
            with claiming("JDoe@example.edu"):
                held.set()
                release.wait(5)
            connection.close()

        worker = threading.Thread(target=first_import)
        worker.start()
        try:
            self.assertTrue(held.wait(5))
            self.assertFalse(lock_is_free("jdoe@example.edu"))
            self.assertTrue(lock_is_free("someone.else@example.edu"))
        finally:
            release.set()
            worker.join(5)
        self.assertTrue(lock_is_free("jdoe@example.edu"))

    def test_a_username_is_claimed_by_one_import_at_a_time(self):
        held, release = threading.Event(), threading.Event()

        def first_import():
            with claiming("", "JDoe"):
                held.set()
                release.wait(5)
            connection.close()

        worker = threading.Thread(target=first_import)
        worker.start()
        try:
            self.assertTrue(held.wait(5))
            self.assertFalse(lock_is_free("username:jdoe"))
            self.assertTrue(lock_is_free("jdoe"))
        finally:
            release.set()
            worker.join(5)
        self.assertTrue(lock_is_free("username:jdoe"))

    def test_a_failed_import_releases_the_email(self):
        with self.assertRaises(ValueError):
            with claiming("jdoe@example.edu"):
                raise ValueError("boom")
        self.assertTrue(lock_is_free("jdoe@example.edu"))


class TestResolveOwner(TestCase):
    def setUp(self):
        self.provider = FakeProvider()
        self.provider.users = {"jdoe": {"id": "jdoe", "email": "jdoe@example.edu", "fullName": "J Doe", "screenName": "", "roleName": ""}}

    def test_create_users_on_returns_the_imported_user(self):
        service = make_service(create_users=True)
        owner = resolve_owner(service, self.provider, "jdoe")
        self.assertEqual(owner.email, "jdoe@example.edu")

    def test_create_users_off_returns_the_fallback(self):
        fallback = create_account(username="admin")
        service = make_service(migrate_all_users=False, create_users=False, fallback_username="admin")
        owner = resolve_owner(service, self.provider, "jdoe")
        self.assertEqual(owner.id, fallback.id)

    def test_unknown_source_user_falls_back(self):
        fallback = create_account(username="admin")
        service = make_service(create_users=True, fallback_username="admin")
        owner = resolve_owner(service, self.provider, "ghost")
        self.assertEqual(owner.id, fallback.id)

    def test_a_fallback_user_that_does_not_exist_falls_through(self):
        admin = create_account(username="admin")
        service = make_service(migrate_all_users=False, create_users=False, fallback_username="nobody")
        self.assertEqual(resolve_owner(service, self.provider, "jdoe").id, admin.id)

    def test_whoever_started_the_migration_comes_before_an_admin(self):
        create_account(username="admin")
        starter = create_account(username="starter")
        service = make_service(migrate_all_users=False, create_users=False, initiated_by="starter")
        self.assertEqual(resolve_owner(service, self.provider, "jdoe").id, starter.id)

    def test_with_nobody_named_at_all_an_administrator_is_used(self):
        administrator = create_account(username="someadmin", is_superuser=True)
        service = make_service(migrate_all_users=False, create_users=False)
        self.assertEqual(resolve_owner(service, self.provider, "jdoe").id, administrator.id)

    def test_a_portal_with_no_administrator_says_so(self):
        service = make_service(migrate_all_users=False, create_users=False)
        with self.assertRaises(ValueError):
            resolve_owner(service, self.provider, "jdoe")


class TestOnlyMediaOwnersAreCreated(TestCase):
    """Users are created only for the owner of an imported media.

    One path to User(): import_media_entry -> resolve_owner -> import_user. Nothing
    enumerates the source directory, so an account owning no media is never touched.
    """

    fixtures = ["fixtures/encoding_profiles.json"]

    def setUp(self):
        self.fallback = create_account(username="admin")
        self.service = make_service(create_users=True, fallback_username="admin")

        self.provider = FakeProvider()
        for name in ["owner", "bystander1", "bystander2", "Guest", "__kms_logo_upload_user__"]:
            self.provider.users[name] = {
                "id": name,
                "email": f"{name}@example.edu",
                "fullName": name,
                "screenName": "",
                "roleName": "",
            }
        self.provider.media = {
            "1_a": {
                "entry": {"id": "1_a", "name": "Lecture", "userId": "owner", "tags": ""},
                "flavors": [{"id": "src", "height": 720, "fileExt": "mp4", "isOriginal": True, "status": 2}],
                "captions": [],
                "categories": [],
            }
        }
        self.provider.downloads = {"src": "fixtures/small_video.mp4"}

    def test_only_the_media_owner_is_created(self):
        before = set(User.objects.values_list("username", flat=True))
        import_media_entry(self.service, self.provider, "1_a")
        created = set(User.objects.values_list("username", flat=True)) - before

        self.assertEqual(created, {"owner"}, "a user with no media was created")

    def test_the_directory_is_never_enumerated(self):
        import_media_entry(self.service, self.provider, "1_a")
        fetched = [source_id for call, source_id in self.provider.calls if call == "fetch_user"]
        self.assertEqual(fetched, ["owner"], "more than the owner was looked up")

    def test_with_create_users_off_nobody_is_created_and_nobody_is_looked_up(self):
        service = make_service(migrate_all_users=False, create_users=False, fallback_username="admin")
        before = User.objects.count()

        media = import_media_entry(service, self.provider, "1_a")

        self.assertEqual(User.objects.count(), before)
        self.assertEqual(media.user_id, self.fallback.id)
        self.assertEqual([c for c in self.provider.calls if c[0] == "fetch_user"], [])

    def test_a_user_record_is_only_written_for_the_owner(self):
        import_media_entry(self.service, self.provider, "1_a")
        rows = MigrationRecord.objects.filter(service=self.service, object_type="user")
        self.assertEqual([row.source_id for row in rows], ["owner"])


class TestKalturaHasNoFallbackOwnerOption(TestCase):
    """The option went away with the "none of the three" state it existed for."""

    def setUp(self):
        self.provider = FakeProvider()
        self.provider.users = {"jdoe": {"id": "jdoe", "email": "jdoe@example.edu", "fullName": "J Doe", "screenName": "", "roleName": ""}}

    def test_it_is_not_a_kaltura_option(self):
        self.assertNotIn("fallback_username", get_provider_class("kaltura").default_options)
        self.assertIn("fallback_username", get_provider_class("kaltura").retired_options)

    def test_the_sources_that_do_ask_for_an_owner_keep_it(self):
        for name in ("youtube", "panopto"):
            self.assertIn("fallback_username", get_provider_class(name).default_options, name)

    def test_a_value_left_over_from_then_is_ignored(self):
        create_account(username="admin")
        starter = create_account(username="starter")
        service = make_service(migrate_all_users=False, create_users=False, fallback_username="starter", initiated_by="admin")
        self.assertEqual(resolve_owner(service, self.provider, "jdoe").username, "admin")
        self.assertNotEqual(resolve_owner(service, self.provider, "jdoe").id, starter.id)
