import re

from django.test import TestCase

from files.tests import create_account


class TemplateGuardsTest(TestCase):
    fixtures = ["fixtures/categories.json", "fixtures/encoding_profiles.json"]

    def _url_block(self, response):
        return re.search(r"MediaCMS\.url = \{(.*?)\};", response.content.decode(), re.S).group(1)

    def test_homepage_canonical_link_points_to_site_root(self):
        response = self.client.get("/", HTTP_HOST="testserver")
        self.assertEqual(response.status_code, 200)
        self.assertIn('<link rel="canonical" href="http://testserver/">', response.content.decode())

    def test_anonymous_url_config_has_null_edit_profile(self):
        response = self.client.get("/")
        self.assertRegex(self._url_block(response), r"editProfile:\s*null,")
        self.assertNotIn("editChannel", self._url_block(response))

    def test_authenticated_url_config_has_edit_profile_url(self):
        user = create_account()
        self.client.force_login(user)
        response = self.client.get("/")
        block = self._url_block(response)
        self.assertIn(f'editProfile: "{user.edit_url()}",', block)
        self.assertIn('editChannel: "', block)

    def test_profile_page_edit_profile_points_to_request_user(self):
        viewer = create_account()
        other = create_account()
        self.client.force_login(viewer)
        response = self.client.get(other.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        block = self._url_block(response)
        self.assertIn(f'editProfile: "{viewer.edit_url()}",', block)
        self.assertNotIn(other.edit_url(), block)
