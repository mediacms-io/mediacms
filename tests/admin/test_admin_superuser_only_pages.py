from django.test import TestCase, override_settings
from django.urls import reverse

from admin_customizations.sidebar import build_workflow_app_list
from admin_customizations.support_bundle import support_bundle_filename
from files.tests import create_account

RESTRICTED_SECTIONS = ["health", "configuration", "system", "database", "support"]
OPEN_SECTIONS = ["moderation", "people", "library", "processing", "engagement", "integrations"]


@override_settings(SECURE_SSL_REDIRECT=False)
class SuperuserOnlyDashboardTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_account(username="diag_superuser", is_superuser=True)
        cls.staff = create_account(username="diag_staff")
        cls.staff.is_staff = True
        cls.staff.save(update_fields=["is_staff"])
        cls.manager = create_account(username="diag_manager", is_manager=True, is_editor=True)

    def test_restricted_sections_return_403_for_non_superuser_staff(self):
        self.client.force_login(self.staff)
        for section in RESTRICTED_SECTIONS:
            with self.subTest(section=section):
                response = self.client.get(reverse("admin:dashboard_section", args=[section]))
                self.assertEqual(response.status_code, 403)

    def test_restricted_sections_return_200_for_superuser(self):
        self.client.force_login(self.superuser)
        for section in RESTRICTED_SECTIONS:
            with self.subTest(section=section):
                response = self.client.get(reverse("admin:dashboard_section", args=[section]))
                self.assertEqual(response.status_code, 200)

    def test_other_sections_stay_open_to_staff(self):
        self.client.force_login(self.staff)
        for section in OPEN_SECTIONS:
            with self.subTest(section=section):
                response = self.client.get(reverse("admin:dashboard_section", args=[section]))
                self.assertEqual(response.status_code, 200)

    def test_non_staff_and_anonymous_are_sent_to_the_admin_login(self):
        for section in RESTRICTED_SECTIONS:
            url = reverse("admin:dashboard_section", args=[section])
            with self.subTest(section=section, user="anonymous"):
                self.assertRedirects(self.client.get(url), f"{reverse('admin:login')}?next={url}", fetch_redirect_response=False)
        self.client.force_login(self.manager)
        for section in RESTRICTED_SECTIONS:
            with self.subTest(section=section, user="manager"):
                self.assertEqual(self.client.get(reverse("admin:dashboard_section", args=[section])).status_code, 302)

    def test_unknown_section_is_still_404(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("admin:dashboard_section", args=["nope"])).status_code, 404)

    def test_support_bundle_is_superuser_only(self):
        for fmt in ("txt", "md"):
            url = reverse("admin:support_bundle", kwargs={"filename": support_bundle_filename(fmt)})
            with self.subTest(fmt=fmt):
                self.client.force_login(self.staff)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.client.force_login(self.superuser)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn("MediaCMS support bundle", response.content.decode())

    def test_support_bundle_unknown_filename_is_403_for_staff_and_404_for_superuser(self):
        url = reverse("admin:support_bundle", kwargs={"filename": "other.txt"})
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.superuser)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_staff_do_not_see_links_to_restricted_pages(self):
        self.client.force_login(self.staff)
        for page in (reverse("admin:index"), reverse("admin:dashboard_section", args=["library"])):
            response = self.client.get(page)
            self.assertEqual(response.status_code, 200)
            for section in RESTRICTED_SECTIONS:
                with self.subTest(page=page, section=section):
                    self.assertNotContains(response, reverse("admin:dashboard_section", args=[section]))

    def test_superuser_sees_links_to_restricted_pages(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("admin:index"))
        for section in RESTRICTED_SECTIONS:
            with self.subTest(section=section):
                self.assertContains(response, reverse("admin:dashboard_section", args=[section]))

    def test_sidebar_hides_diagnostic_links_unless_superuser(self):
        raw = [
            {
                "name": "files",
                "app_label": "files",
                "app_url": "#",
                "has_module_perms": True,
                "models": [{"name": "Pages", "object_name": "Page", "admin_url": "/admin/files/page/", "view_only": False, "perms": {}}],
            }
        ]
        for is_superuser, expected in ((False, False), (True, True)):
            site = next(app for app in build_workflow_app_list(raw, is_superuser=is_superuser) if app["app_label"] == "site")
            names = [model["object_name"] for model in site["models"]]
            with self.subTest(is_superuser=is_superuser):
                self.assertEqual("SiteHealth" in names and "SiteDatabase" in names, expected)
                self.assertIn("Page", names)
