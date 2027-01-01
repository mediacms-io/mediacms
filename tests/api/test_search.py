from django.core.files import File
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from files.models import Category, Media, Tag
from files.tests import create_account
from rbac.models import RBACGroup, RBACMembership


class TestSearch(TestCase):
    fixtures = ["fixtures/categories.json", "fixtures/encoding_profiles.json"]

    def setUp(self):
        self.client = Client()
        self.password = 'this_is_a_fake_password'
        self.user = create_account(password=self.password)

        with open('fixtures/test_image2.jpg', "rb") as f:
            myfile = File(f)
            self.media1 = Media.objects.create(title="Python Tutorial", description="Learn Python programming", user=self.user, media_file=myfile)

        with open('fixtures/test_image2.jpg', "rb") as f:
            myfile = File(f)
            self.media2 = Media.objects.create(
                title="Django Framework",
                description="Web development with Django",
                user=self.user,
                media_file=myfile,
            )

        with open('fixtures/test_image2.jpg', "rb") as f:
            myfile = File(f)
            self.media3 = Media.objects.create(
                title="JavaScript Basics",
                description="Introduction to JavaScript",
                user=self.user,
                media_file=myfile,
            )
        self.category = Category.objects.first()
        self.tag = Tag.objects.create(title="programming", user=self.user)

        self.media1.category.add(self.category)
        self.media2.category.add(self.category)
        self.media1.tags.add(self.tag)
        self.media2.tags.add(self.tag)

        self.media1.update_search_vector()
        self.media2.update_search_vector()
        self.media3.update_search_vector()

    def test_search_by_title(self):
        """Test searching media by title"""
        url = '/api/v1/search?q=python'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200, "Search endpoint should return 200")

        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media1.title, media_titles, "Media with 'Python' in title should be in results")
        self.assertNotIn(self.media3.title, media_titles, "Media without 'Python' should not be in results")

    def test_search_matches_the_uploaders_name_but_not_their_email(self):
        self.user.name = "Quentin Zebrowski"
        self.user.email = "zq9mailbox@example.org"
        self.user.save()
        self.media1.update_search_vector()

        by_name = [item['title'] for item in self.client.get('/api/v1/search?q=zebrowski').data['results']]
        self.assertIn(self.media1.title, by_name)
        self.assertFalse(self.client.get('/api/v1/search?q=zq9mailbox').data['results'])

    def test_search_by_category(self):
        """Test searching media by category uid"""
        url = f'/api/v1/search?c={self.category.uid}'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200, "Category search endpoint should return 200")

        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media1.title, media_titles, "Media in category should be in results")
        self.assertIn(self.media2.title, media_titles, "Media in category should be in results")
        self.assertNotIn(self.media3.title, media_titles, "Media not in category should not be in results")

    @staticmethod
    def _category_queries(captured):
        return len([q for q in captured.captured_queries if "files_category" in q["sql"]])

    def _add_rbac_category(self):
        """Put media1 and media2 in an RBAC category, and return it with a member of its group"""
        rbac_category = Category.objects.create(title="Restricted", user=self.user, is_rbac_category=True)
        self.media1.category.add(rbac_category)
        self.media2.category.add(rbac_category)
        group = RBACGroup.objects.create(name="Staff")
        group.categories.add(rbac_category)
        member = create_account(password=self.password)
        RBACMembership.objects.create(user=member, rbac_group=group)
        return rbac_category, member

    def _categories_by_title(self, user=None, query=None):
        client = Client()
        if user:
            client.login(username=user.username, password=self.password)
        response = client.get(f'/api/v1/search?{query or f"c={self.category.uid}"}')
        return {item['title']: {cat['title'] for cat in item['categories_info']} for item in response.data['results']}

    def test_search_by_category_query_count_does_not_grow_with_results(self):
        """Categories of the results are loaded once, not once per media"""
        rbac_category, member = self._add_rbac_category()
        url = f'/api/v1/search?c={self.category.uid}'
        clients = {"anonymous": Client(), "owner": Client(), "member": Client()}
        clients["owner"].login(username=self.user.username, password=self.password)
        clients["member"].login(username=member.username, password=self.password)

        before = {}
        for viewer, client in clients.items():
            with CaptureQueriesContext(connection) as captured:
                response = client.get(url)
            self.assertEqual(len(response.data['results']), 2)
            before[viewer] = self._category_queries(captured)

        for i in range(5):
            with open('fixtures/test_image2.jpg', "rb") as f:
                media = Media.objects.create(title=f"Extra {i}", user=self.user, media_file=File(f))
            media.category.add(self.category, rbac_category)

        for viewer, client in clients.items():
            with self.subTest(viewer=viewer):
                with CaptureQueriesContext(connection) as captured:
                    response = client.get(url)
                self.assertEqual(len(response.data['results']), 7)
                self.assertEqual(self._category_queries(captured), before[viewer])

    @override_settings(USE_RBAC=True)
    def test_categories_info_shows_rbac_category_only_to_members(self):
        rbac_category, member = self._add_rbac_category()
        non_member = create_account(password=self.password)
        editor = create_account(password=self.password, is_editor=True)
        normal = {self.category.title}

        for viewer, user, expected in [
            ("anonymous", None, normal),
            ("non-member", non_member, normal),
            ("owner who is not a member", self.user, normal),
            ("editor who is not a member", editor, normal),
            ("member", member, normal | {rbac_category.title}),
        ]:
            with self.subTest(viewer=viewer):
                self.assertEqual(self._categories_by_title(user), {self.media1.title: expected, self.media2.title: expected})

    def test_categories_info_lists_each_media_own_categories(self):
        other = Category.objects.exclude(pk=self.category.pk).first()
        self.media2.category.add(other)

        self.assertEqual(
            self._categories_by_title(),
            {self.media1.title: {self.category.title}, self.media2.title: {self.category.title, other.title}},
        )
        self.assertEqual(self._categories_by_title(query="q=javascript"), {self.media3.title: set()})

    def test_search_by_category_legacy_title_link(self):
        """Old ?c=<title> links keep working"""
        url = f'/api/v1/search?c={self.category.title}'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200, "Legacy category search should return 200")

        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media1.title, media_titles, "Media in category should be in results")
        self.assertNotIn(self.media3.title, media_titles, "Media not in category should not be in results")

    def test_search_by_category_uid_disambiguates_same_title(self):
        """Two categories with the same title are told apart by uid"""
        duplicate = Category.objects.create(title=self.category.title, user=self.user)
        self.media3.category.add(duplicate)

        response = self.client.get(f'/api/v1/search?c={duplicate.uid}')
        media_titles = [item['title'] for item in response.data['results']]

        self.assertIn(self.media3.title, media_titles, "Media of the requested category should be in results")
        self.assertNotIn(self.media1.title, media_titles, "Media of the same titled category should not leak in")

    def test_search_by_tag(self):
        """Test searching media by tag"""
        url = f'/api/v1/search?t={self.tag.title}'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200, "Tag search endpoint should return 200")

        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media1.title, media_titles, "Media with tag should be in results")
        self.assertIn(self.media2.title, media_titles, "Media with tag should be in results")
        self.assertNotIn(self.media3.title, media_titles, "Media without tag should not be in results")

    def test_search_by_category_title(self):
        """A media is findable by the title of a category it belongs to"""
        url = f'/api/v1/search?q={self.category.title}'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media1.title, media_titles, "Media in the category should be in results")
        self.assertIn(self.media2.title, media_titles, "Media in the category should be in results")
        self.assertNotIn(self.media3.title, media_titles, "Media outside the category should not be in results")

    def test_search_by_category_description(self):
        """The category description is searchable too.

        The migration service writes the source tree path there, so this is how an
        imported media is found by where it sat in the source portal.
        """
        self.category.description = "Engineering 1st Term Electronics"
        self.category.save()
        self.media1.update_search_vector()

        response = self.client.get('/api/v1/search?q=electronics')

        self.assertEqual(response.status_code, 200)
        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media1.title, media_titles)
        self.assertNotIn(self.media3.title, media_titles)

    def test_adding_a_category_refreshes_the_search_vector(self):
        """The vector is written on save, but m2m is written after it, so attaching a
        category has to refresh it or the category text is always a save behind.
        """
        category = Category.objects.create(title="Astrophysics", user=self.user)
        self.media3.category.add(category)

        response = self.client.get('/api/v1/search?q=astrophysics')

        self.assertEqual(response.status_code, 200)
        media_titles = [item['title'] for item in response.data['results']]
        self.assertIn(self.media3.title, media_titles, "the vector was not refreshed when the category was added")

    def test_removing_a_category_refreshes_the_search_vector(self):
        url = f'/api/v1/search?q={self.category.title}'
        before = [item['title'] for item in self.client.get(url).data['results']]
        self.assertIn(self.media1.title, before, "the category was not searchable to begin with")

        self.media1.category.remove(self.category)

        after = [item['title'] for item in self.client.get(url).data['results']]
        self.assertNotIn(self.media1.title, after, "the media still matches a category it left")

    def test_search_with_media_type_filter(self):
        """Test searching with media type filter"""
        url = '/api/v1/search?q=tutorial&media_type=video'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200, "Media type filtered search should return 200")

        with open('fixtures/test_image2.jpg', "rb") as f:
            myfile = File(f)
            image_media = Media.objects.create(
                title="Tutorial Image",
                description="Tutorial image description",
                user=self.user,
                media_file=myfile,
            )
        image_media.update_search_vector()

        url = '/api/v1/search?q=tutorial&media_type=video'
        response = self.client.get(url)

        media_titles = [item['title'] for item in response.data['results']]
        self.assertNotIn(image_media.title, media_titles, "Image media should not be in results")
