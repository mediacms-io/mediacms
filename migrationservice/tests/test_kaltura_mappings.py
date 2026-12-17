from django.test import TestCase

from files.models import EncodeProfile
from migrationservice.providers.kaltura import (
    APPEAR_IN_LIST_MEMBERS_ONLY,
    APPEAR_IN_LIST_PARTNER,
    CATEGORY_OPEN,
    CATEGORY_PRIVATE,
    CATEGORY_PUBLIC,
    CATEGORY_RESTRICTED,
    CONTRIBUTION_ALL,
    CONTRIBUTION_MEMBERS,
    DISPLAY_IN_SEARCH_NONE,
    DISPLAY_IN_SEARCH_PARTNER_ONLY,
    DISPLAY_IN_SEARCH_RECYCLED,
    KMS_TREE,
    LMS_TREE,
    MODERATION_APPROVED,
    MODERATION_AUTO_APPROVED,
    PRIVACY_ALL,
    PRIVACY_AUTHENTICATED,
    PRIVACY_MEMBERS_ONLY,
    ancestor_categories,
    category_title_and_description,
    category_tree_kind,
    category_type,
    course_name_from_metadata,
    is_ignored_category,
    is_importable_category,
    is_instance_root,
    is_selectable_category,
    match_flavors_to_profiles,
    media_state,
    mediacms_role,
    needs_rbac_group,
    sanitize_username,
    unique_category_title,
)


class TestMediaState(TestCase):
    def test_no_categories_is_private(self):
        self.assertEqual(media_state([]), "private")

    def test_any_public_category_is_public(self):
        self.assertEqual(media_state([PRIVACY_MEMBERS_ONLY, PRIVACY_ALL]), "public")

    def test_requires_authentication_and_restricted_categories_are_private(self):
        self.assertEqual(media_state([PRIVACY_AUTHENTICATED, PRIVACY_MEMBERS_ONLY]), "private")
        self.assertEqual(media_state([PRIVACY_AUTHENTICATED]), "private")

    def test_display_in_search_none_downgrades_public_to_unlisted(self):
        self.assertEqual(media_state([PRIVACY_ALL], DISPLAY_IN_SEARCH_NONE), "unlisted")

    def test_display_in_search_none_never_promotes_private(self):
        self.assertEqual(media_state([], DISPLAY_IN_SEARCH_NONE), "private")

    def test_the_ordinary_display_in_search_value_does_not_downgrade(self):
        # PARTNER_ONLY is what every normal entry carries: read as "hidden" it turned every
        # public entry on a portal into an unlisted one
        self.assertEqual(media_state([PRIVACY_ALL], DISPLAY_IN_SEARCH_PARTNER_ONLY), "public")

    def test_a_recycled_entry_is_downgraded(self):
        self.assertEqual(media_state([PRIVACY_ALL], DISPLAY_IN_SEARCH_RECYCLED), "unlisted")

    def test_a_public_category_dict_is_public(self):
        category = {"privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_ALL}
        self.assertEqual(media_state([category]), "public")

    def test_a_public_category_that_only_members_may_add_to_is_still_public(self):
        category = {"privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_MEMBERS}
        self.assertEqual(media_state([category]), "public")

    def test_unapproved_media_is_private_wherever_it_sits(self):
        category = {"privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_ALL}
        self.assertEqual(media_state([category], None, 1), "private")

    def test_approved_media_keeps_its_category_state(self):
        category = {"privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_ALL}
        self.assertEqual(media_state([category], None, MODERATION_APPROVED), "public")
        self.assertEqual(media_state([category], None, MODERATION_AUTO_APPROVED), "public")

    def test_an_entry_kms_keeps_unlisted_is_unlisted_although_that_category_is_open(self):
        unlisted = {"fullName": "MediaSpace>unlisted", "privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_ALL, "privacyContexts": "MediaSpace"}
        self.assertEqual(media_state([unlisted]), "unlisted")

    def test_an_lms_unlisted_category_is_unlisted(self):
        self.assertEqual(media_state([{"fullName": "moodle_jPsFc>unlisted", "privacy": PRIVACY_ALL, "privacyContexts": ""}]), "unlisted")

    def test_kms_private_is_private_whatever_its_own_privacy(self):
        self.assertEqual(media_state([{"fullName": "MediaSpace>private", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}]), "private")

    def test_archive_and_playlists_do_not_count(self):
        for name in ["MediaSpace>archive", "MediaSpace>playlists"]:
            self.assertEqual(media_state([{"fullName": name, "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}]), "private", name)

    def test_an_entry_unlisted_and_published_to_a_public_gallery_is_public(self):
        gallery = {"fullName": "MediaSpace>site>galleries>Education", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        unlisted = {"fullName": "MediaSpace>unlisted", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        self.assertEqual(media_state([gallery, unlisted]), "public")

    def test_an_entry_unlisted_and_published_only_to_a_private_channel_is_unlisted(self):
        channel = {"fullName": "MediaSpace>site>channels>Staff", "privacy": PRIVACY_MEMBERS_ONLY, "privacyContexts": "MediaSpace"}
        unlisted = {"fullName": "MediaSpace>unlisted", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        self.assertEqual(media_state([channel, unlisted]), "unlisted")

    def test_kms_private_decides_over_kms_unlisted_and_galleries(self):
        gallery = {"fullName": "MediaSpace>site>galleries>Education", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        unlisted = {"fullName": "MediaSpace>unlisted", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        private = {"fullName": "MediaSpace>private", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        self.assertEqual(media_state([gallery, unlisted, private]), "private")

    def test_unmoderated_media_marked_unlisted_is_still_private(self):
        unlisted = {"fullName": "MediaSpace>unlisted", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        self.assertEqual(media_state([unlisted], None, 1), "private")

    def test_a_gallery_named_like_housekeeping_is_a_real_gallery(self):
        gallery = {"fullName": "MediaSpace>site>galleries>Unlisted", "privacy": PRIVACY_ALL, "privacyContexts": "MediaSpace"}
        self.assertEqual(media_state([gallery]), "public")


class TestCategoryType(TestCase):
    """A KMS category type is not a field. It is the three permission fields read
    together, and the values below come from a live portal.
    """

    def test_public(self):
        self.assertEqual(category_type({"privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_ALL}), CATEGORY_PUBLIC)

    def test_open(self):
        self.assertEqual(category_type({"privacy": PRIVACY_AUTHENTICATED, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_ALL}), CATEGORY_OPEN)

    def test_restricted_by_contribution(self):
        self.assertEqual(category_type({"privacy": PRIVACY_AUTHENTICATED, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_MEMBERS}), CATEGORY_RESTRICTED)

    def test_public_restricted_is_public_not_restricted(self):
        self.assertEqual(category_type({"privacy": PRIVACY_ALL, "appearInList": APPEAR_IN_LIST_PARTNER, "contributionPolicy": CONTRIBUTION_MEMBERS}), CATEGORY_PUBLIC)

    def test_shared_repository_lands_on_private(self):
        self.assertEqual(category_type({"privacy": PRIVACY_MEMBERS_ONLY, "appearInList": APPEAR_IN_LIST_MEMBERS_ONLY, "contributionPolicy": CONTRIBUTION_MEMBERS}), CATEGORY_PRIVATE)

    def test_restricted_by_listing(self):
        self.assertEqual(category_type({"privacy": PRIVACY_AUTHENTICATED, "appearInList": APPEAR_IN_LIST_MEMBERS_ONLY, "contributionPolicy": CONTRIBUTION_ALL}), CATEGORY_RESTRICTED)

    def test_private(self):
        self.assertEqual(category_type({"privacy": PRIVACY_MEMBERS_ONLY, "appearInList": APPEAR_IN_LIST_MEMBERS_ONLY, "contributionPolicy": CONTRIBUTION_MEMBERS}), CATEGORY_PRIVATE)

    def test_an_unknown_combination_is_read_restrictively(self):
        self.assertEqual(category_type({}), CATEGORY_RESTRICTED)


class TestRoleMapping(TestCase):
    """The map is per migration data now, matched on the role id first and the name
    second, because ids are exact within a partner while names are whatever an
    administrator typed.
    """

    MAP = [
        {"id": "3", "name": "Content Moderator", "role": "editor"},
        {"id": "", "name": "Content Uploader", "role": "manager"},
        {"id": "2", "name": "Publisher Administrator", "role": "admin"},
    ]

    def test_the_id_is_matched_first(self):
        self.assertEqual(mediacms_role("2", "renamed at the source", self.MAP), "admin")

    def test_the_name_is_matched_when_the_row_has_no_id(self):
        self.assertEqual(mediacms_role("11", "Content Uploader", self.MAP), "manager")

    def test_the_name_match_is_case_insensitive(self):
        self.assertEqual(mediacms_role("", "content moderator", self.MAP), "editor")

    def test_an_unmapped_role_is_a_plain_user(self):
        self.assertEqual(mediacms_role("99", "Something Else", self.MAP), "")
        self.assertEqual(mediacms_role("", "", self.MAP), "")

    def test_an_id_that_matches_nothing_falls_back_to_the_name(self):
        self.assertEqual(mediacms_role("99", "Content Moderator", self.MAP), "editor")

    def test_the_shipped_default_map(self):
        self.assertEqual(mediacms_role("", "Content Moderator"), "editor")
        self.assertEqual(mediacms_role("", "Content Uploader"), "manager")

    def test_the_kmc_label_does_not_stop_a_portal_name_matching(self):
        self.assertEqual(mediacms_role("", "Manager"), "admin")
        self.assertEqual(mediacms_role("", "Publisher Administrator"), "admin")
        self.assertEqual(mediacms_role("", "Player Designer"), "manager")

    def test_a_portal_that_reports_the_label_too_still_matches(self):
        self.assertEqual(mediacms_role("", "Manager (KMC)"), "admin")

    def test_the_shipped_system_roles(self):
        self.assertEqual(mediacms_role("", "adminRole"), "advancedUser")
        self.assertEqual(mediacms_role("", "unmoderatedAdminRole"), "editor")
        self.assertEqual(mediacms_role("", "privateOnlyRole"), "")

    def test_a_qualifier_does_not_collapse_distinct_roles(self):
        rows = [{"id": "", "name": "Manager (KMC)", "role": "admin"}]
        self.assertEqual(mediacms_role("", "Site Manager", rows), "")
        self.assertEqual(mediacms_role("", "Player Designer"), "manager")
        self.assertEqual(mediacms_role("", "Manager"), "admin")
        self.assertEqual(mediacms_role("", "Publisher Administrator"), "admin")

    def test_an_empty_map_grants_nothing(self):
        self.assertEqual(mediacms_role("2", "Publisher Administrator", []), "")


class TestCategoryTitles(TestCase):
    def test_kms_scaffolding_is_dropped_and_path_becomes_description(self):
        title, description = category_title_and_description("MediaSpace>site>galleries>Engineering>1. Term>Electronics")
        self.assertEqual(title, "Electronics")
        self.assertEqual(description, "Engineering: 1. Term: Electronics")

    def test_channels_scaffolding_is_dropped_too(self):
        title, description = category_title_and_description("MediaSpace>site>channels>Physics")
        self.assertEqual(title, "Physics")
        self.assertEqual(description, "Physics")

    def test_missing_root_still_works(self):
        title, description = category_title_and_description("Engineering>Electronics")
        self.assertEqual(title, "Electronics")
        self.assertEqual(description, "Engineering: Electronics")

    def test_empty_input(self):
        self.assertEqual(category_title_and_description(""), ("", ""))

    def test_title_is_truncated_to_the_model_limit(self):
        title, _ = category_title_and_description("A>" + "x" * 200)
        self.assertEqual(len(title), 100)

    def test_a_leaf_name_replaces_the_last_segment(self):
        title, description = category_title_and_description("moodle_jPsFc>site>channels>14", "Intro to Databases")
        self.assertEqual(title, "Intro to Databases")
        self.assertEqual(description, "Intro to Databases")

    def test_a_leaf_name_leaves_the_rest_of_the_path_alone(self):
        title, description = category_title_and_description("moodle_jPsFc>site>channels>14>Week 1", "Intro to Databases")
        self.assertEqual(title, "Intro to Databases")
        self.assertEqual(description, "14: Intro to Databases")

    def test_a_real_category_named_channels_is_not_treated_as_scaffolding(self):
        title, description = category_title_and_description("Channels>Student Productions")
        self.assertEqual(title, "Student Productions")
        self.assertEqual(description, "Channels: Student Productions")


class TestAncestorCategories(TestCase):
    def test_a_kms_path_gives_the_categories_above_it(self):
        self.assertEqual(
            ancestor_categories(
                "MediaSpace>site>galleries>Guides>Kaltura>Interactive Video",
                "771961>771967>771968>839899>839903>839905",
            ),
            [("839899", "MediaSpace>site>galleries>Guides"), ("839903", "MediaSpace>site>galleries>Guides>Kaltura")],
        )

    def test_the_scaffolding_and_the_instance_root_are_never_parents(self):
        self.assertEqual(ancestor_categories("MediaSpace>site>channels>Physics", "771961>771966>771969>839921"), [])

    def test_a_portal_with_no_kms_tree_keeps_its_own_hierarchy(self):
        self.assertEqual(ancestor_categories("Engineering>Electronics", "10>11"), [("10", "Engineering")])

    def test_an_incontext_child_rolls_up_to_its_course_and_no_further(self):
        self.assertEqual(
            ancestor_categories("moodle>site>channels>14>InContext", "1>2>3>4>5"),
            [("4", "moodle>site>channels>14")],
        )

    def test_incontext_is_never_offered_as_a_parent_itself(self):
        self.assertEqual(ancestor_categories("moodle>site>channels>14>InContext>Week 1", "1>2>3>4>5>6"), [("4", "moodle>site>channels>14")])

    def test_a_top_level_category_has_no_parents(self):
        self.assertEqual(ancestor_categories("MediaSpace", "771961"), [])

    def test_ids_that_do_not_line_up_with_the_path_are_refused(self):
        self.assertEqual(ancestor_categories("A>B>C", "1>2"), [])
        self.assertEqual(ancestor_categories("A>B", ""), [])


class TestNeedsRbacGroup(TestCase):
    """Both of KMS's restriction fields, as a live portal reports them."""

    def test_no_restriction_on_either_field_needs_no_group(self):
        self.assertFalse(needs_rbac_group({"privacy": 1, "appearInList": 1, "privacyContexts": "MediaSpace"}))

    def test_a_private_listing_needs_a_group_even_with_a_public_library(self):
        self.assertTrue(needs_rbac_group({"privacy": 1, "appearInList": 3, "privacyContexts": "MediaSpace"}))

    def test_requires_authentication_needs_a_group(self):
        self.assertTrue(needs_rbac_group({"privacy": 2, "appearInList": 1, "privacyContexts": "MediaSpace"}))

    def test_members_only_needs_a_group(self):
        self.assertTrue(needs_rbac_group({"privacy": 3, "appearInList": 3, "privacyContexts": "MediaSpace"}))

    def test_an_unrecognised_privacy_value_needs_a_group(self):
        self.assertTrue(needs_rbac_group({"privacy": 99, "appearInList": 1, "privacyContexts": "MediaSpace"}))

    def test_an_lms_tree_has_no_permissions_to_carry(self):
        self.assertFalse(needs_rbac_group({"privacy": 3, "appearInList": 3, "privacyContexts": ""}))


class TestCourseNameFromMetadata(TestCase):
    """Custom metadata as a live Moodle LTI integration writes it"""

    MOODLE = (
        '<?xml version="1.0"?>\n<metadata><Detail><Key>commentsPrivate</Key><Value/></Detail><Detail><Key>CourseName</Key><Value>Generic course with existing users added</Value></Detail></metadata>\n'
    )
    CHANNEL = "<metadata><AllowCommentsInChannel>true</AllowCommentsInChannel></metadata>"

    def test_the_course_name_is_read_out_of_the_detail_list(self):
        self.assertEqual(course_name_from_metadata([self.MOODLE]), "Generic course with existing users added")

    def test_the_documents_a_category_carries_are_searched_in_turn(self):
        self.assertEqual(course_name_from_metadata([self.CHANNEL, self.MOODLE]), "Generic course with existing users added")

    def test_metadata_without_a_course_name_says_nothing(self):
        self.assertEqual(course_name_from_metadata([self.CHANNEL]), "")

    def test_an_empty_value_is_not_a_name(self):
        self.assertEqual(course_name_from_metadata(["<metadata><Detail><Key>CourseName</Key><Value/></Detail></metadata>"]), "")

    def test_unparseable_metadata_is_skipped_rather_than_raised(self):
        self.assertEqual(course_name_from_metadata(["not xml at all", self.MOODLE]), "Generic course with existing users added")

    def test_nothing_at_all(self):
        self.assertEqual(course_name_from_metadata([]), "")
        self.assertEqual(course_name_from_metadata(None), "")


class TestUniqueCategoryTitle(TestCase):
    def test_free_title_is_returned_unchanged(self):
        self.assertEqual(unique_category_title("Electronics", "Engineering", set()), "Electronics")

    def test_collision_appends_the_parent(self):
        self.assertEqual(
            unique_category_title("Electronics", "Engineering", {"Electronics"}),
            "Electronics (Engineering)",
        )

    def test_second_collision_falls_back_to_a_counter(self):
        taken = {"Electronics", "Electronics (Engineering)"}
        self.assertEqual(unique_category_title("Electronics", "Engineering", taken), "Electronics (2)")

    def test_collision_without_a_parent_uses_a_counter(self):
        self.assertEqual(unique_category_title("Electronics", "", {"Electronics"}), "Electronics (2)")

    def test_a_long_title_collision_terminates_and_stays_within_the_limit(self):
        long_title = "x" * 100
        result = unique_category_title(long_title, "Engineering", {long_title})
        self.assertNotEqual(result, long_title)
        self.assertLessEqual(len(result), 100)

    def test_repeated_long_title_collisions_keep_producing_new_titles(self):
        long_title = "y" * 100
        taken = {long_title}
        for _ in range(5):
            result = unique_category_title(long_title, "Engineering", taken)
            self.assertNotIn(result, taken)
            self.assertLessEqual(len(result), 100)
            taken.add(result)


class TestFlavorMatching(TestCase):
    fixtures = ["fixtures/encoding_profiles.json"]

    def setUp(self):
        self.profiles = list(EncodeProfile.objects.filter(active=True))

    def test_each_flavor_lands_on_its_own_profile(self):
        flavors = [
            {"id": "f720", "height": 720, "fileExt": "mp4"},
            {"id": "f360", "height": 360, "fileExt": "mp4"},
        ]
        pairs = match_flavors_to_profiles(flavors, self.profiles)
        matched = {flavor["id"]: profile.resolution for flavor, profile in pairs}
        self.assertEqual(matched, {"f720": 720, "f360": 360})

    def test_a_flavor_with_no_exact_profile_gets_the_nearest_one(self):
        pairs = match_flavors_to_profiles([{"id": "f540", "height": 540, "fileExt": "mp4"}], self.profiles)
        self.assertEqual(pairs[0][1].resolution, 480)

    def test_two_flavors_never_share_a_profile(self):
        flavors = [
            {"id": "f716", "height": 716, "fileExt": "mp4"},
            {"id": "f720", "height": 720, "fileExt": "mp4"},
        ]
        pairs = match_flavors_to_profiles(flavors, self.profiles)
        resolutions = [profile.resolution for _flavor, profile in pairs]
        self.assertEqual(len(resolutions), len(set(resolutions)))
        exact = [flavor["id"] for flavor, profile in pairs if profile.resolution == 720]
        self.assertEqual(exact, ["f720"])

    def test_unsupported_extensions_are_dropped(self):
        pairs = match_flavors_to_profiles([{"id": "fmov", "height": 720, "fileExt": "mov"}], self.profiles)
        self.assertEqual(pairs, [])

    def test_gif_profiles_are_never_matched(self):
        flavors = [{"id": "f720", "height": 720, "fileExt": "mp4"}]
        pairs = match_flavors_to_profiles(flavors, self.profiles)
        self.assertTrue(all(profile.extension != "gif" for _flavor, profile in pairs))

    def test_no_flavors_gives_no_pairs(self):
        self.assertEqual(match_flavors_to_profiles([], self.profiles), [])

    def test_a_flavor_whose_best_profile_is_taken_falls_back_instead_of_vanishing(self):
        flavors = [
            {"id": "f716", "height": 716, "fileExt": "mp4"},
            {"id": "f720", "height": 720, "fileExt": "mp4"},
        ]
        pairs = match_flavors_to_profiles(flavors, self.profiles)
        matched_ids = sorted(flavor["id"] for flavor, _profile in pairs)
        self.assertEqual(matched_ids, ["f716", "f720"])
        exact = [flavor["id"] for flavor, profile in pairs if profile.resolution == 720]
        self.assertEqual(exact, ["f720"])

    def test_inactive_profiles_are_never_matched(self):
        all_profiles = list(EncodeProfile.objects.all())
        pairs = match_flavors_to_profiles([{"id": "f720", "height": 720, "fileExt": "mp4"}], all_profiles)
        self.assertTrue(all(profile.active for _flavor, profile in pairs))


class TestSanitizeUsername(TestCase):
    def test_valid_characters_survive(self):
        self.assertEqual(sanitize_username("j.doe@example.edu"), "j.doe@example.edu")

    def test_invalid_characters_become_dashes(self):
        self.assertEqual(sanitize_username("cn=John Doe,ou=staff"), "cn-John-Doe-ou-staff")

    def test_with_username_matching_invalid_characters_become_underscores_as_for_saml_and_lti(self):
        self.assertEqual(sanitize_username("cn=John Doe,ou=staff", True), "cn_John_Doe_ou_staff")
        self.assertEqual(sanitize_username(" john+lab ", True), "john_lab")
        self.assertEqual(sanitize_username("john--smith", True), "john--smith")
        self.assertEqual(sanitize_username("", True), "migrated-user")

    def test_empty_input_gets_a_placeholder(self):
        self.assertEqual(sanitize_username(""), "migrated-user")

    def test_length_is_capped(self):
        self.assertEqual(len(sanitize_username("x" * 300)), 150)
        self.assertEqual(len(sanitize_username("x" * 300, True)), 150)

    def test_truncation_never_leaves_a_trailing_dash(self):
        self.assertFalse(sanitize_username("a" * 149 + "-" + "b" * 100).endswith("-"))


class TestImportableCategory(TestCase):
    """Categories now arrive only via the media that belong to them, so the scope
    check is root agnostic: no KMS root has to be configured.
    """

    def test_galleries_and_channels_are_importable(self):
        self.assertTrue(is_importable_category("MediaSpace>site>galleries>Engineering>Electronics"))
        self.assertTrue(is_importable_category("MediaSpace>site>channels>Physics"))
        self.assertTrue(is_importable_category("moodle_jPsFc>site>galleries>Course A"))
        self.assertTrue(is_importable_category("ltigeneric_8yrU6>site>channels>Course B"))

    def test_kms_housekeeping_is_not_importable(self):
        for name in [
            "MediaSpace>private",
            "MediaSpace>unlisted",
            "MediaSpace>archive",
            "MediaSpace>playlists",
            "moodle_jPsFc>unlisted",
        ]:
            self.assertFalse(is_importable_category(name), name)

    def test_kms_containers_are_not_importable(self):
        for name in ["MediaSpace>site", "MediaSpace>site>galleries", "MediaSpace>site>channels"]:
            self.assertFalse(is_importable_category(name), name)

    def test_nested_filters_is_not_importable(self):
        self.assertFalse(is_importable_category("moodle_jPsFc>site>nestedFilters>Anything"))

    def test_a_portal_not_using_kms_keeps_its_categories(self):
        self.assertTrue(is_importable_category("Lectures>2024>Autumn"))
        self.assertTrue(is_importable_category("Engineering"))

    def test_a_category_with_no_full_name_is_kept(self):
        self.assertTrue(is_importable_category(""))
        self.assertTrue(is_importable_category(None))


class TestFlavorMatchingAgainstRealKalturaData(TestCase):
    """Flavors as actually returned by a live Kaltura for a 4K entry.

    The source carries two flavors at 360p, and MediaCMS has one profile per resolution,
    so without a bound the loser cascaded down to 144p.
    """

    fixtures = ["fixtures/encoding_profiles.json"]

    REAL_FLAVORS = [
        {"id": "0_bc3x0tth", "height": 272, "fileExt": "mp4"},
        {"id": "0_lbjtepjd", "height": 360, "fileExt": "mp4"},
        {"id": "0_1pe3qcic", "height": 360, "fileExt": "mp4"},
        {"id": "0_jiwr1rzu", "height": 576, "fileExt": "mp4"},
        {"id": "0_3ns4wrgj", "height": 720, "fileExt": "mp4"},
        {"id": "0_txgbq8ao", "height": 1080, "fileExt": "mp4"},
    ]

    def setUp(self):
        self.profiles = list(EncodeProfile.objects.filter(active=True))

    def matched(self):
        return {flavor["id"]: profile.resolution for flavor, profile in match_flavors_to_profiles(self.REAL_FLAVORS, self.profiles)}

    def test_every_flavor_lands_near_its_real_height(self):
        for flavor in self.REAL_FLAVORS:
            resolution = self.matched().get(flavor["id"])
            if resolution is None:
                continue
            ratio = resolution / flavor["height"]
            self.assertGreater(ratio, 0.5, f"{flavor['id']} at {flavor['height']}p filed as {resolution}p")
            self.assertLess(ratio, 1.5, f"{flavor['id']} at {flavor['height']}p filed as {resolution}p")

    def test_the_duplicate_resolution_is_skipped_not_misfiled(self):
        matched = self.matched()
        at_360 = [fid for fid, res in matched.items() if res == 360]
        self.assertEqual(len(at_360), 1, "both 360p flavors were assigned somewhere")
        self.assertNotIn(144, matched.values(), "a flavor was filed as 144p with no 144p source")

    def test_no_profile_takes_two_flavors(self):
        resolutions = list(self.matched().values())
        self.assertEqual(len(resolutions), len(set(resolutions)))

    def test_a_flavor_with_no_height_is_skipped(self):
        pairs = match_flavors_to_profiles([{"id": "broken", "height": 0, "fileExt": "mp4"}], self.profiles)
        self.assertEqual(pairs, [])


class TestTreeKind(TestCase):
    """LMS and KMS are told apart by privacyContexts, which is Kaltura's own switch for
    whether the permission fields on a category mean anything at all.
    """

    def test_a_category_inside_a_privacy_context_is_kms(self):
        self.assertEqual(category_tree_kind({"privacyContexts": "MediaSpace"}), KMS_TREE)

    def test_a_category_with_no_privacy_context_is_lms(self):
        self.assertEqual(category_tree_kind({"privacyContexts": ""}), LMS_TREE)

    def test_a_payload_without_the_field_is_read_as_kms(self):
        self.assertEqual(category_tree_kind({}), KMS_TREE)

    def test_an_lms_category_is_private_whatever_its_permission_fields(self):
        for privacy in (PRIVACY_ALL, PRIVACY_MEMBERS_ONLY):
            category = {"privacyContexts": "", "privacy": privacy, "contributionPolicy": CONTRIBUTION_MEMBERS}
            self.assertEqual(category_type(category), CATEGORY_PRIVATE)

    def test_an_entry_only_in_lms_courses_is_private_and_a_public_gallery_still_wins(self):
        course = {"privacyContexts": "", "privacy": PRIVACY_ALL, "fullName": "moodle_x>site>channels>15"}
        gallery = {"privacyContexts": "MediaSpace", "privacy": PRIVACY_ALL, "fullName": "MediaSpace>site>galleries>Education"}
        self.assertEqual(media_state([course]), "private")
        self.assertEqual(media_state([course, gallery]), "public")

    def test_the_same_fields_inside_a_context_are_honoured(self):
        category = {"privacyContexts": "MediaSpace", "privacy": PRIVACY_MEMBERS_ONLY, "contributionPolicy": CONTRIBUTION_MEMBERS}
        self.assertEqual(category_type(category), CATEGORY_PRIVATE)


class TestIgnoredCategories(TestCase):
    def test_incontext_in_an_lms_tree_is_ignored(self):
        category = {"privacyContexts": "", "name": "InContext", "fullName": "lti_x>site>channels>Course 1>InContext"}
        self.assertTrue(is_ignored_category(category))

    def test_incontext_in_a_kms_tree_is_a_real_category(self):
        category = {"privacyContexts": "MediaSpace", "name": "InContext", "fullName": "MediaSpace>site>galleries>InContext"}
        self.assertFalse(is_ignored_category(category))

    def test_an_ordinary_lms_course_is_not_ignored(self):
        category = {"privacyContexts": "", "name": "Course 1", "fullName": "lti_x>site>channels>Course 1"}
        self.assertFalse(is_ignored_category(category))


class TestSelectableCategories(TestCase):
    def test_only_top_level_is_offered(self):
        self.assertTrue(is_selectable_category("MediaSpace"))
        self.assertTrue(is_selectable_category("ltigeneric_8yrU6"))
        self.assertFalse(is_selectable_category("MediaSpace>site>channels>Physics"))
        self.assertFalse(is_selectable_category("MediaSpace>site"))
        self.assertFalse(is_selectable_category(""))


class TestInstanceRoots(TestCase):
    def test_a_root_with_a_site_child_is_scaffolding(self):
        paths = {"MediaSpace", "MediaSpace>site", "MediaSpace>site>galleries>Engineering"}
        self.assertTrue(is_instance_root("MediaSpace", paths))

    def test_a_plain_portals_top_level_category_is_real(self):
        paths = {"Engineering", "Engineering>2024"}
        self.assertFalse(is_instance_root("Engineering", paths))

    def test_anything_below_top_level_is_never_a_root(self):
        paths = {"MediaSpace", "MediaSpace>site>galleries>Engineering"}
        self.assertFalse(is_instance_root("MediaSpace>site>galleries>Engineering", paths))
