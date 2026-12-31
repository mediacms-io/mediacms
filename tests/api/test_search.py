from django.core.files import File
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext

from files import helpers
from files.models import Category, EncodeProfile, Encoding, Media, Tag
from files.tests import create_account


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


class SearchPreviewUrlTest(TestCase):
    fixtures = ["fixtures/categories.json", "fixtures/encoding_profiles.json"]

    def setUp(self):
        self.client = Client()
        self.password = 'this_is_a_fake_password'
        self.user = create_account(password=self.password)
        self.category = Category.objects.first()
        self.preview_profile = EncodeProfile.objects.filter(name="preview", extension="mp4").first()
        self.h264_profile = EncodeProfile.objects.filter(name="h264-360").first()

    def make_media(self, title, media_type=None, encodings=(), preview_file_path=""):
        with open('fixtures/test_image2.jpg', "rb") as f:
            media = Media.objects.create(title=title, user=self.user, media_file=File(f))
        media.category.add(self.category)
        for profile, encoding_status, media_file in encodings:
            Encoding.objects.create(media=media, profile=profile, status=encoding_status, media_file=media_file)
        updates = {"listable": True, "preview_file_path": preview_file_path}
        if media_type:
            updates["media_type"] = media_type
        Media.objects.filter(pk=media.pk).update(**updates)
        return media

    def search(self):
        url = f'/api/v1/search?c={self.category.uid}'
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response

    def encoding_queries(self, captured):
        return len([q for q in captured.captured_queries if 'files_encoding' in q['sql']])

    def preview_urls(self, response):
        return {item['title']: item['preview_url'] for item in response.data['results']}

    def test_encoding_queries_do_not_grow_with_results(self):
        for i in range(2):
            self.make_media(f"Preview count {i}", encodings=[(self.preview_profile, "success", f"encoded/preview_count_{i}.mp4")])

        with CaptureQueriesContext(connection) as small:
            response = self.search()
        self.assertEqual(len(response.data['results']), 2)

        for i in range(2, 7):
            self.make_media(f"Preview count {i}", encodings=[(self.preview_profile, "success", f"encoded/preview_count_{i}.mp4")])

        with CaptureQueriesContext(connection) as large:
            response = self.search()
        self.assertEqual(len(response.data['results']), 7)

        self.assertEqual(self.encoding_queries(large), self.encoding_queries(small))

    def test_preview_url_uses_the_preview_encoding_when_the_path_is_not_stored(self):
        media = self.make_media(
            "Preview fallback",
            encodings=[
                (self.h264_profile, "success", "encoded/fallback_360.mp4"),
                (self.preview_profile, "success", "encoded/fallback_preview.mp4"),
            ],
        )
        encoding = media.encodings.get(profile=self.preview_profile)

        self.assertEqual(self.preview_urls(self.search())["Preview fallback"], helpers.url_from_path(encoding.media_file.path))

    def test_preview_url_uses_the_stored_preview_path(self):
        self.make_media(
            "Preview stored",
            encodings=[(self.preview_profile, "success", "encoded/other_preview.mp4")],
            preview_file_path="/srv/media_files/encoded/stored_preview.mp4",
        )

        self.assertEqual(self.preview_urls(self.search())["Preview stored"], helpers.url_from_path("/srv/media_files/encoded/stored_preview.mp4"))

    def test_preview_url_is_null_without_a_preview_encoding(self):
        self.make_media("Preview missing", encodings=[(self.h264_profile, "success", "encoded/missing_360.mp4")])

        self.assertIsNone(self.preview_urls(self.search())["Preview missing"])

    def test_preview_url_follows_the_preview_encoding_file_regardless_of_status(self):
        self.make_media("Preview failed", encodings=[(self.preview_profile, "fail", "")])
        self.make_media("Preview pending", encodings=[(self.preview_profile, "pending", "")])
        failed_with_file = self.make_media("Preview failed with file", encodings=[(self.preview_profile, "fail", "encoded/failed_preview.mp4")])
        encoding = failed_with_file.encodings.get(profile=self.preview_profile)

        urls = self.preview_urls(self.search())
        self.assertIsNone(urls["Preview failed"])
        self.assertIsNone(urls["Preview pending"])
        self.assertEqual(urls["Preview failed with file"], helpers.url_from_path(encoding.media_file.path))

    def test_preview_url_is_null_for_non_video_media(self):
        self.make_media("Preview image", media_type="image")
        self.make_media("Preview audio", media_type="audio")

        urls = self.preview_urls(self.search())
        self.assertIsNone(urls["Preview image"])
        self.assertIsNone(urls["Preview audio"])

    def test_preview_url_matches_the_model_property_on_the_detail_endpoint(self):
        fallback = self.make_media("Preview detail fallback", encodings=[(self.preview_profile, "success", "encoded/detail_preview.mp4")])
        missing = self.make_media("Preview detail missing")

        search_urls = {item['friendly_token']: item['preview_url'] for item in self.search().data['results']}
        for media in (fallback, missing):
            media.refresh_from_db()
            detail = self.client.get(f'/api/v1/media/{media.friendly_token}')
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(search_urls[media.friendly_token], media.preview_url)
            self.assertEqual(detail.data['preview_url'], media.preview_url)
