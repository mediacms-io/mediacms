import io
import os
import uuid
from unittest import mock

from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.contrib.admin.sites import site as admin_site
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from files import methods
from files.models import Category, Media, MediaPermission, Tag
from files.tests import create_account, create_media
from rbac.models import RBACGroup, RBACMembership
from users.adapter import MyAccountAdapter
from users.admin import UserAdmin
from users.forms import ChannelForm, SignupForm, UserForm
from users.models import Channel, Notification, User
from users.validators import (
    ASCIIUsernameValidator,
    LEssRestrictiveUsernameValidator,
    custom_username_validators,
)

PASSWORD = "models_pass_5555"


def make_user(prefix, **kwargs):
    token = uuid.uuid4().hex[:10]
    return create_account(username=f"{prefix}_{token}", email=f"{prefix}_{token}@example.com", password=PASSWORD, **kwargs)


def unique(prefix):
    return f"{prefix} {uuid.uuid4().hex[:10]}"


def large_png():
    buffer = io.BytesIO()
    Image.frombytes("RGB", (1000, 1000), os.urandom(3_000_000)).save(buffer, format="PNG")
    return SimpleUploadedFile("huge.png", buffer.getvalue(), content_type="image/png")


def rgba_png(size=(400, 400), name="logo.png"):
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    box = (size[0] // 4, size[1] // 4, (size[0] * 3) // 4, (size[1] * 3) // 4)
    image.paste(Image.new("RGBA", (box[2] - box[0], box[3] - box[1]), (255, 0, 0, 255)), (box[0], box[1]))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def rgb_jpeg(size=(400, 400), name="logo.jpg"):
    buffer = io.BytesIO()
    Image.new("RGB", size, (0, 128, 255)).save(buffer, format="JPEG", quality=90)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def upload(image, fmt, name, **save_kwargs):
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, **save_kwargs)
    return SimpleUploadedFile(name, buffer.getvalue())


def half_transparent():
    image = Image.new("RGBA", (400, 400), (255, 0, 0, 255))
    image.paste(Image.new("RGBA", (200, 400), (0, 0, 0, 0)), (0, 0))
    return image


class UserModelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user("model", name="Model User")

    def test_str_shows_name_and_email(self):
        self.assertEqual(str(self.user), f"Model User - {self.user.email}")

    def test_urls(self):
        self.assertEqual(self.user.get_absolute_url(), f"/user/{self.user.username}/")
        self.assertEqual(self.user.get_absolute_url(api=True), f"/api/v1/users/{self.user.username}")
        self.assertEqual(self.user.edit_url(), f"/user/{self.user.username}/edit")
        channel = Channel.objects.get(user=self.user)
        self.assertEqual(self.user.default_channel_edit_url(), f"/channel/{channel.friendly_token}/edit")

    def test_a_default_channel_is_created_for_new_users(self):
        channels = Channel.objects.filter(user=self.user)
        self.assertEqual(channels.count(), 1)
        self.assertEqual(channels.first().title, "default")

    def test_channel_urls_are_none_without_a_channel(self):
        Channel.objects.filter(user=self.user).delete()
        self.assertIsNone(self.user.default_channel_edit_url())
        self.assertIsNone(self.user.banner_thumbnail_url())

    def test_thumbnail_urls_point_to_media_url(self):
        self.assertEqual(self.user.thumbnail_url(), f"{settings.MEDIA_URL}userlogos/user.jpg")
        self.assertEqual(self.user.banner_thumbnail_url(), f"{settings.MEDIA_URL}userlogos/banner.jpg")

    def test_thumbnail_url_is_none_without_logo(self):
        self.user.logo = ""
        self.assertIsNone(self.user.thumbnail_url())

    def test_transparent_png_logo_keeps_its_alpha_channel(self):
        user = make_user("logo")
        user.logo.save("logo.png", rgba_png(), save=True)
        user.refresh_from_db()
        self.assertTrue(user.logo.name.endswith(".png"))
        stored = Image.open(user.logo.path)
        self.assertEqual(stored.format, "PNG")
        self.assertEqual(stored.size, (200, 200))
        self.assertEqual(stored.mode, "RGBA")
        self.assertEqual(stored.getpixel((0, 0))[3], 0)
        self.assertEqual(stored.getpixel((100, 100))[3], 255)

    def test_jpeg_logo_stays_jpeg(self):
        user = make_user("jpeglogo")
        user.logo.save("logo.jpg", rgb_jpeg(), save=True)
        user.refresh_from_db()
        self.assertTrue(user.logo.name.endswith(".jpg"))
        stored = Image.open(user.logo.path)
        self.assertEqual(stored.format, "JPEG")
        self.assertEqual(stored.size, (200, 200))

    def test_opaque_logo_with_an_alpha_channel_is_stored_as_png(self):
        sources = (
            ("RGBA", "PNG", "logo.png"),
            ("LA", "PNG", "logo_la.png"),
        )
        for mode, fmt, name in sources:
            user = make_user(mode.lower() + fmt.lower())
            user.logo.save(name, upload(Image.new(mode, (400, 400), "white"), fmt, name), save=True)
            user.refresh_from_db()
            self.assertTrue(user.logo.name.endswith(".png"), name)
            self.assertEqual(Image.open(user.logo.path).format, "PNG")

    def test_logo_in_a_format_browsers_cannot_show_is_converted(self):
        photo = Image.new("RGB", (400, 400), (0, 128, 255))
        for fmt, name in (("BMP", "logo.bmp"), ("TIFF", "logo.tiff")):
            user = make_user(fmt.lower())
            user.logo.save(name, upload(photo, fmt, name), save=True)
            user.refresh_from_db()
            self.assertTrue(user.logo.name.endswith(".jpg"))
            self.assertEqual(Image.open(user.logo.path).format, "JPEG")

    def test_transparent_logo_in_other_formats_is_stored_as_png(self):
        image = half_transparent()
        sources = (
            ("TIFF", "logo.tif", {}),
            ("WEBP", "logo.webp", {"lossless": True}),
            ("GIF", "logo.gif", {"transparency": 0}),
            ("PNG", "logo_palette.png", {"transparency": 0}),
        )
        for fmt, name, kwargs in sources:
            user = make_user(fmt.lower())
            source = image.convert("P") if name.endswith((".gif", "palette.png")) else image
            user.logo.save(name, upload(source, fmt, name, **kwargs), save=True)
            user.refresh_from_db()
            self.assertTrue(user.logo.name.endswith(".png"), fmt)
            stored = Image.open(user.logo.path)
            self.assertEqual(stored.format, "PNG")
            self.assertEqual(stored.convert("RGBA").getpixel((0, 100))[3], 0)

    def test_save_strips_html_from_text_fields(self):
        self.user.name = "<script>alert(1)</script>Clean"
        self.user.description = "<p>Hello <b>world</b></p>"
        self.user.title = "<i>Dr</i>"
        self.user.save()
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "alert(1)Clean")
        self.assertEqual(self.user.description, "Hello world")
        self.assertEqual(self.user.title, "Dr")

    def test_email_is_verified_follows_allauth_email_address(self):
        self.assertFalse(self.user.email_is_verified)
        address = EmailAddress.objects.create(user=self.user, email=self.user.email, verified=False, primary=True)
        self.assertFalse(self.user.email_is_verified)
        address.verified = True
        address.save()
        self.assertTrue(self.user.email_is_verified)

    def test_media_info_points_to_the_user_media_listing(self):
        self.assertEqual(self.user.media_info, {"results": [], "user_media": f"/api/v1/media?author={self.user.username}"})

    def test_playlists_info_lists_the_users_playlists(self):
        playlist = self.user.playlists.create(title="My list", description="desc")
        info = self.user.playlists_info
        self.assertEqual(len(info), 1)
        self.assertEqual(info[0]["title"], "My list")
        self.assertEqual(info[0]["description"], "desc")
        self.assertEqual(info[0]["url"], playlist.get_absolute_url())
        self.assertEqual(info[0]["media_count"], 0)

    def test_notification_str_is_the_username(self):
        notification = Notification.objects.create(user=self.user, action="comment", notify=True)
        self.assertEqual(str(notification), self.user.username)


class UserMediaCountTest(TestCase):
    def test_listable_media_count_excludes_private_media(self):
        user = make_user("counter")
        create_media(user, title=unique("public"), state="public")
        create_media(user, title=unique("private"), state="private")
        self.assertEqual(Media.objects.filter(user=user, listable=True).count(), 1)

    def test_user_admin_annotates_listable_media_count(self):
        user = make_user("admin_counter")
        create_media(user, title=unique("public"), state="public")
        create_media(user, title=unique("private"), state="private")
        request = RequestFactory().get("/admin/")
        request.user = make_user("admin_root", is_superuser=True)
        annotated = UserAdmin(User, admin_site).get_queryset(request).get(pk=user.pk)
        self.assertEqual(annotated.media_count_annot, 1)
        self.assertEqual(UserAdmin(User, admin_site).media_count(annotated), 1)

    def test_user_admin_count_follows_an_owner_change(self):
        old_owner = make_user("old_owner")
        new_owner = make_user("new_owner")
        media = create_media(old_owner, title=unique("moved"), state="public")
        methods.change_media_owner(media.id, new_owner)
        request = RequestFactory().get("/admin/")
        request.user = make_user("admin_owner_change", is_superuser=True)
        counts = dict(UserAdmin(User, admin_site).get_queryset(request).filter(pk__in=[old_owner.pk, new_owner.pk]).values_list("pk", "media_count_annot"))
        self.assertEqual(counts, {old_owner.pk: 0, new_owner.pk: 1})


class SetRoleFromMappingTest(TestCase):
    def setUp(self):
        self.user = make_user("role")

    def test_each_role_grants_its_flag(self):
        expectations = {
            "advancedUser": "advancedUser",
            "editor": "is_editor",
            "manager": "is_manager",
        }
        for role, field in expectations.items():
            self.assertTrue(self.user.set_role_from_mapping(role))
            self.user.refresh_from_db()
            self.assertTrue(getattr(self.user, field), role)

    def test_admin_role_grants_superuser_and_staff(self):
        self.user.set_role_from_mapping("admin")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_superuser)
        self.assertTrue(self.user.is_staff)

    def test_unknown_role_removes_every_privilege(self):
        self.user.is_superuser = self.user.is_staff = self.user.advancedUser = self.user.is_editor = self.user.is_manager = True
        self.user.save()
        self.assertTrue(self.user.set_role_from_mapping("user"))
        self.user.refresh_from_db()
        for field in ("is_superuser", "is_staff", "advancedUser", "is_editor", "is_manager"):
            self.assertFalse(getattr(self.user, field), field)


class UserRBACAccessTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = make_user("owner")
        cls.member = make_user("member")
        cls.contributor = make_user("contributor")
        cls.manager = make_user("rbacmanager")
        cls.outsider = make_user("outsider")
        cls.category = Category.objects.create(title=unique("rbac cat"), is_rbac_category=True)
        cls.other_category = Category.objects.create(title=unique("other cat"))
        cls.group = RBACGroup.objects.create(name=unique("group"))
        cls.group.categories.add(cls.category)
        for user, role in ((cls.member, "member"), (cls.contributor, "contributor"), (cls.manager, "manager")):
            RBACMembership.objects.create(user=user, rbac_group=cls.group, role=role)
        cls.media = create_media(cls.owner, title=unique("rbac media"), state="private", category=[cls.category])

    def test_rbac_groups_and_categories(self):
        self.assertEqual(list(self.member.get_user_rbac_groups()), [self.group])
        self.assertEqual(list(self.outsider.get_user_rbac_groups()), [])
        self.assertEqual(list(self.member.get_rbac_categories_as_member()), [self.category])
        self.assertEqual(list(self.member.get_rbac_categories_as_contributor()), [])
        self.assertEqual(list(self.contributor.get_rbac_categories_as_contributor()), [self.category])
        self.assertEqual(list(self.manager.get_rbac_categories_as_contributor()), [self.category])

    def test_category_access_follows_role_hierarchy(self):
        table = {
            self.member: (True, False, False),
            self.contributor: (True, True, False),
            self.manager: (True, True, True),
            self.outsider: (False, False, False),
        }
        for user, (member, contributor, manager) in table.items():
            self.assertEqual(user.has_member_access_to_category(self.category), member, user.username)
            self.assertEqual(user.has_contributor_access_to_category(self.category), contributor, user.username)
            self.assertEqual(user.has_manager_access_to_category(self.category), manager, user.username)
            self.assertFalse(user.has_member_access_to_category(self.other_category))

    def test_owner_has_every_access_to_own_media(self):
        self.assertTrue(self.owner.has_member_access_to_media(self.media))
        self.assertTrue(self.owner.has_contributor_access_to_media(self.media))
        self.assertTrue(self.owner.has_owner_access_to_media(self.media))

    @override_settings(USE_RBAC=True)
    def test_media_access_through_rbac_follows_role_hierarchy(self):
        table = {
            self.member: (True, False, False),
            self.contributor: (True, True, False),
            self.manager: (True, True, True),
            self.outsider: (False, False, False),
        }
        for user, (member, contributor, owner) in table.items():
            self.assertEqual(user.has_member_access_to_media(self.media), member, user.username)
            self.assertEqual(user.has_contributor_access_to_media(self.media), contributor, user.username)
            self.assertEqual(user.has_owner_access_to_media(self.media), owner, user.username)

    @override_settings(USE_RBAC=False)
    def test_rbac_membership_grants_nothing_when_rbac_is_disabled(self):
        self.assertFalse(self.manager.has_member_access_to_media(self.media))
        self.assertFalse(self.manager.has_contributor_access_to_media(self.media))
        self.assertFalse(self.manager.has_owner_access_to_media(self.media))

    @override_settings(USE_RBAC=False)
    def test_media_access_through_explicit_sharing(self):
        table = {
            "viewer": (True, False, False),
            "editor": (True, True, False),
            "owner": (True, True, True),
        }
        for permission, (member, contributor, owner) in table.items():
            user = make_user(permission)
            MediaPermission.objects.create(user=user, owner_user=self.owner, media=self.media, permission=permission)
            self.assertEqual(user.has_member_access_to_media(self.media), member, permission)
            self.assertEqual(user.has_contributor_access_to_media(self.media), contributor, permission)
            self.assertEqual(user.has_owner_access_to_media(self.media), owner, permission)


class NewUserNotificationTest(TestCase):
    def setUp(self):
        mail.outbox = []

    @override_settings(ADMINS_NOTIFICATIONS={"NEW_USER": True}, ADMIN_EMAIL_LIST=["admins@example.com"])
    def test_admins_are_emailed_about_new_users(self):
        user = make_user("fresh")
        messages = [m for m in mail.outbox if m.to == ["admins@example.com"]]
        self.assertEqual(len(messages), 1)
        self.assertIn("New user just registered", messages[0].subject)
        self.assertIn(user.email, messages[0].body)
        self.assertIn(user.get_absolute_url(), messages[0].body)

    @override_settings(ADMINS_NOTIFICATIONS={"NEW_USER": True}, ADMIN_EMAIL_LIST=["admins@example.com"])
    def test_bulk_imports_can_skip_the_notification(self):
        user = User(username=f"bulk_{uuid.uuid4().hex[:8]}", email=f"bulk_{uuid.uuid4().hex[:8]}@example.com", name="Bulk")
        user._skip_admin_notification = True
        user.save()
        self.assertEqual(mail.outbox, [])
        self.assertTrue(Channel.objects.filter(user=user).exists())

    @override_settings(ADMINS_NOTIFICATIONS={"NEW_USER": False})
    def test_no_notification_when_disabled(self):
        make_user("quiet")
        self.assertEqual(mail.outbox, [])

    def test_updating_an_existing_user_sends_nothing_and_keeps_one_channel(self):
        user = make_user("existing")
        mail.outbox = []
        user.name = "Changed"
        user.save()
        self.assertEqual(mail.outbox, [])
        self.assertEqual(Channel.objects.filter(user=user).count(), 1)


class UserDeletionCleanupTest(TestCase):
    def test_deleting_a_user_removes_their_media_tags_and_categories(self):
        user = make_user("leaving")
        other = make_user("staying")
        media = create_media(user, title=unique("leaving media"))
        kept_media = create_media(other, title=unique("staying media"))
        tag = Tag.objects.create(title=unique("tag").replace(" ", "-"), user=user)
        category = Category.objects.create(title=unique("cat"), user=user)

        user.delete()

        self.assertFalse(Media.objects.filter(pk=media.pk).exists())
        self.assertFalse(Tag.objects.filter(pk=tag.pk).exists())
        self.assertFalse(Category.objects.filter(pk=category.pk).exists())
        self.assertTrue(Media.objects.filter(pk=kept_media.pk).exists())


class ChannelModelTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user("channel")

    def test_save_strips_html_and_assigns_a_stable_friendly_token(self):
        channel = Channel.objects.create(user=self.user, title="<b>Extra</b>", description="<p>desc</p>")
        self.assertEqual(channel.title, "Extra")
        self.assertEqual(channel.description, "desc")
        token = channel.friendly_token
        self.assertTrue(token)
        channel.title = "Renamed"
        channel.save()
        self.assertEqual(channel.friendly_token, token)

    def test_friendly_tokens_are_unique(self):
        tokens = {Channel.objects.create(user=self.user, title=f"c{i}").friendly_token for i in range(5)}
        self.assertEqual(len(tokens), 5)

    def test_transparent_png_banner_keeps_its_alpha_channel(self):
        channel = Channel.objects.get(user=self.user, title="default")
        channel.banner_logo.save("banner.png", rgba_png(size=(1800, 400), name="banner.png"), save=True)
        channel.refresh_from_db()
        self.assertTrue(channel.banner_logo.name.endswith(".png"))
        stored = Image.open(channel.banner_logo.path)
        self.assertEqual(stored.format, "PNG")
        self.assertEqual(stored.size, (900, 200))
        self.assertEqual(stored.mode, "RGBA")
        self.assertEqual(stored.getpixel((0, 0))[3], 0)
        self.assertEqual(stored.getpixel((450, 100))[3], 255)

    def test_photo_banner_is_stored_as_jpeg(self):
        channel = Channel.objects.get(user=self.user, title="default")
        channel.banner_logo.save("banner.bmp", upload(Image.new("RGB", (1800, 400), (0, 128, 255)), "BMP", "banner.bmp"), save=True)
        channel.refresh_from_db()
        self.assertTrue(channel.banner_logo.name.endswith(".jpg"))
        stored = Image.open(channel.banner_logo.path)
        self.assertEqual(stored.format, "JPEG")
        self.assertEqual(stored.size, (900, 200))

    def test_str_and_urls(self):
        channel = Channel.objects.get(user=self.user, title="default")
        self.assertEqual(str(channel), f"{self.user.username} -default")
        self.assertEqual(channel.get_absolute_url(), f"/channel/{channel.friendly_token}")
        self.assertEqual(channel.get_absolute_url(edit=True), f"/channel/{channel.friendly_token}/edit")
        self.assertEqual(channel.edit_url, f"/channel/{channel.friendly_token}/edit")


class UsernameValidatorTest(TestCase):
    def test_ascii_validator_accepts_allowed_characters(self):
        validator = ASCIIUsernameValidator()
        for username in ("john", "john.doe", "john_doe", "john-doe", "john@example.com", "J0hn"):
            validator(username)

    def test_ascii_validator_rejects_other_characters(self):
        validator = ASCIIUsernameValidator()
        for username in ("john doe", "jöhn", "john/doe", "john!", "名前", ""):
            with self.assertRaises(ValidationError, msg=username):
                validator(username)

    def test_portal_uses_the_ascii_validator(self):
        self.assertEqual(len(custom_username_validators), 1)
        self.assertIsInstance(custom_username_validators[0], ASCIIUsernameValidator)

    def test_less_restrictive_validator_accepts_unicode(self):
        validator = LEssRestrictiveUsernameValidator()
        for username in ("jöhn", "名前", "john doe", "o'neil"):
            validator(username)

    def test_less_restrictive_validator_rejects_filesystem_reserved_characters(self):
        validator = LEssRestrictiveUsernameValidator()
        for username in ("a/b", "a\\b", "a:b", "a*b", "a?b", 'a"b', "a<b", "a>b", "a|b", "a%b", "a#b", "a&b", "a`b", "a=b", "a~b", "a\x01b"):
            with self.assertRaises(ValidationError, msg=username):
                validator(username)


class AccountAdapterTest(TestCase):
    def setUp(self):
        self.adapter = MyAccountAdapter()

    def test_email_without_at_sign_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, "Email is not valid"):
            self.adapter.clean_email("not-an-email")

    @override_settings(RESTRICTED_DOMAINS_FOR_USER_REGISTRATION=["blocked.com"], ALLOWED_DOMAINS_FOR_USER_REGISTRATION=[])
    def test_restricted_domain_is_rejected(self):
        with self.assertRaisesMessage(ValidationError, "Domain is restricted from registering"):
            self.adapter.clean_email("someone@blocked.com")
        self.assertEqual(self.adapter.clean_email("someone@fine.com"), "someone@fine.com")

    @override_settings(ALLOWED_DOMAINS_FOR_USER_REGISTRATION=["org.com"], RESTRICTED_DOMAINS_FOR_USER_REGISTRATION=[])
    def test_only_allowed_domains_may_register_when_a_list_is_set(self):
        self.assertEqual(self.adapter.clean_email("someone@org.com"), "someone@org.com")
        with self.assertRaisesMessage(ValidationError, "Domain is not in the permitted list"):
            self.adapter.clean_email("someone@elsewhere.com")

    def test_signup_is_open_according_to_settings(self):
        request = RequestFactory().get("/")
        with self.settings(USERS_CAN_SELF_REGISTER=True):
            self.assertTrue(self.adapter.is_open_for_signup(request))
        with self.settings(USERS_CAN_SELF_REGISTER=False):
            self.assertFalse(self.adapter.is_open_for_signup(request))

    @override_settings(SSL_FRONTEND_HOST="https://portal.example.com")
    def test_email_confirmation_link_uses_the_public_host(self):
        user = make_user("confirm")
        address = EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=False)
        confirmation = EmailConfirmationHMAC(address)
        url = self.adapter.get_email_confirmation_url(RequestFactory().get("/"), confirmation)
        self.assertEqual(url, f"https://portal.example.com/accounts/confirm-email/{confirmation.key}/")

    @override_settings(SSL_FRONTEND_HOST="https://portal.example.com")
    def test_password_reset_link_ignores_the_request_host(self):
        request = RequestFactory().post("/accounts/password/reset/", HTTP_HOST="evil.example")
        url = MyAccountAdapter(request).get_reset_password_from_key_url("3-abc/def")
        self.assertEqual(url, "https://portal.example.com/accounts/password/reset/key/3-abc/def/")

    @override_settings(SSL_FRONTEND_HOST="https://portal.example.com")
    def test_password_reset_email_points_at_the_public_host_whatever_the_request_host(self):
        user = make_user("resetvictim")
        mail.outbox = []
        response = self.client.post(reverse("account_reset_password"), {"email": user.email}, HTTP_HOST="evil.example")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://portal.example.com/accounts/password/reset/key/", mail.outbox[0].body)
        self.assertNotIn("evil.example", mail.outbox[0].body)

    def test_send_mail_renders_and_sends_the_template(self):
        user = make_user("reset")
        mail.outbox = []
        self.adapter.send_mail("account/email/password_reset_key", user.email, {"user": user, "password_reset_url": "https://x/reset", "request": None})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [user.email])
        self.assertIn("https://x/reset", mail.outbox[0].body)

    def test_send_mail_does_not_swallow_delivery_errors(self):
        user = make_user("resetfail")
        with mock.patch("users.adapter.get_interactive_email_connection"):
            with mock.patch.object(self.adapter, "render_mail") as render_mail:
                message = mock.Mock()
                message.send.side_effect = OSError("smtp down")
                render_mail.return_value = message
                with self.assertRaises(OSError):
                    self.adapter.send_mail(
                        "account/email/password_reset_key",
                        user.email,
                        {"user": user, "password_reset_url": "https://x/reset", "request": None},
                    )
                message.send.assert_called_once_with(fail_silently=False)


class UserFormTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user("form")
        cls.manager = make_user("manager", is_manager=True)

    def test_plain_user_cannot_see_role_or_feature_fields(self):
        fields = set(UserForm(self.user, instance=self.user).fields)
        self.assertEqual(fields, {"name", "description", "logo", "notification_on_comments"})

    def test_manager_sees_role_fields(self):
        fields = set(UserForm(self.manager, instance=self.user).fields)
        self.assertEqual(fields, {"name", "description", "logo", "notification_on_comments", "advancedUser", "is_manager", "is_editor"})

    @override_settings(USERS_NEEDS_TO_BE_APPROVED=True)
    def test_manager_sees_approval_field_when_approval_is_required(self):
        self.assertIn("is_approved", UserForm(self.manager, instance=self.user).fields)
        self.assertNotIn("is_approved", UserForm(self.user, instance=self.user).fields)

    def test_name_is_read_only_for_social_accounts(self):
        SocialAccount.objects.create(user=self.user, provider="saml", uid=uuid.uuid4().hex)
        form = UserForm(self.user, instance=self.user)
        self.assertTrue(form.fields["name"].widget.attrs.get("readonly"))
        self.assertNotIn("readonly", UserForm(self.manager, instance=self.manager).fields["name"].widget.attrs)

    def test_logo_over_two_megabytes_is_rejected(self):
        form = UserForm(self.user, {"name": "Someone"}, {"logo": large_png()}, instance=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("Image file too large ( > 2mb )", form.errors["logo"])

    def test_existing_logo_is_kept_when_none_is_uploaded(self):
        form = UserForm(self.user, {"name": "Someone"}, instance=self.user)
        self.assertTrue(form.is_valid(), form.errors)

    def test_cleared_logo_is_rejected(self):
        form = UserForm(self.user, {"name": "Someone", "logo-clear": "on"}, instance=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("Please provide a logo", form.errors["logo"])

    def test_signup_form_stores_the_name(self):
        form = SignupForm({"name": "Signed Up"})
        self.assertTrue(form.is_valid())
        form.signup(None, self.user)
        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Signed Up")

    def test_channel_banner_over_two_megabytes_is_rejected(self):
        channel = Channel.objects.get(user=self.user)
        form = ChannelForm({}, {"banner_logo": large_png()}, instance=channel)
        self.assertFalse(form.is_valid())
        self.assertIn("Image file too large ( > 2mb )", form.errors["banner_logo"])

    def test_cleared_channel_banner_is_rejected(self):
        channel = Channel.objects.get(user=self.user)
        form = ChannelForm({"banner_logo-clear": "on"}, instance=channel)
        self.assertFalse(form.is_valid())
        self.assertIn("Please provide a banner", form.errors["banner_logo"])


class UserAdminTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("admin", is_superuser=True)
        cls.target = make_user("findme", name="Findable Person")

    def test_user_model_is_registered_with_the_custom_admin(self):
        self.assertIsInstance(admin_site._registry[User], UserAdmin)

    def test_superuser_can_search_users_in_admin(self):
        self.client.force_login(self.admin)
        response = self.client.get(f"/{settings.DJANGO_ADMIN_URL}users/user/", {"q": "Findable"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.target.username)
        self.assertEqual(response.context["cl"].result_count, 1)

    def test_admin_change_form_hides_sensitive_fields(self):
        self.client.force_login(self.admin)
        response = self.client.get(f"/{settings.DJANGO_ADMIN_URL}users/user/{self.target.pk}/change/")
        self.assertEqual(response.status_code, 200)
        fields = response.context["adminform"].form.fields
        self.assertNotIn("password", fields)
        self.assertNotIn("is_approved", fields)
        self.assertIn("is_manager", fields)
