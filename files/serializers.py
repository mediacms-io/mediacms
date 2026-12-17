from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.urls import reverse
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from users.models import User

from .forms import MediaPublishForm
from .helpers import get_alphanumeric_and_spaces, get_default_state
from .methods import (
    can_edit_category,
    change_media_owner,
    is_media_allowed_type,
    is_mediacms_editor,
)
from .models import Category, Comment, EncodeProfile, Media, Playlist, Tag

# TODO: put them in a more DRY way


class MediaSerializer(serializers.ModelSerializer):
    # to be used in APIs as show related media
    user = serializers.ReadOnlyField(source="user.username")
    url = serializers.SerializerMethodField()
    api_url = serializers.SerializerMethodField()
    thumbnail_url = serializers.SerializerMethodField()
    author_profile = serializers.SerializerMethodField()
    author_thumbnail = serializers.SerializerMethodField()
    category_uids = serializers.ListField(child=serializers.CharField(), required=False, write_only=True)
    tag_titles = serializers.ListField(child=serializers.CharField(), required=False, write_only=True)
    owner = serializers.CharField(required=False, write_only=True)

    def get_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.get_absolute_url())

    def get_api_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.get_absolute_url(api=True))

    def get_thumbnail_url(self, obj):
        if obj.thumbnail_url:
            return self.context["request"].build_absolute_uri(obj.thumbnail_url)
        else:
            return None

    def get_author_profile(self, obj):
        return self.context["request"].build_absolute_uri(obj.author_profile())

    def get_author_thumbnail(self, obj):
        return self.context["request"].build_absolute_uri(obj.author_thumbnail())

    class Meta:
        model = Media
        read_only_fields = (
            "friendly_token",
            "user",
            "add_date",
            "media_type",
            "duration",
            "encoding_status",
            "views",
            "likes",
            "dislikes",
            "reported_times",
            "size",
            "is_reviewed",
            "featured",
        )
        fields = (
            "friendly_token",
            "url",
            "api_url",
            "user",
            "title",
            "description",
            "add_date",
            "views",
            "media_type",
            "state",
            "duration",
            "thumbnail_url",
            "is_reviewed",
            "preview_url",
            "author_name",
            "author_profile",
            "author_thumbnail",
            "encoding_status",
            "views",
            "likes",
            "dislikes",
            "reported_times",
            "featured",
            "user_featured",
            "size",
            # "category",
            "enable_comments",
            "allow_download",
            "category_uids",
            "tag_titles",
            "owner",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')

        if False and request and 'category' in self.fields:
            # this is not working
            user = request.user
            if is_mediacms_editor(user):
                pass
            else:
                if getattr(settings, 'USE_RBAC', False):
                    # Filter category queryset based on user permissions
                    non_rbac_categories = Category.objects.filter(is_rbac_category=False)
                    rbac_categories = user.get_rbac_categories_as_contributor()
                    self.fields['category'].queryset = non_rbac_categories.union(rbac_categories)

    def _publish_form(self):
        user = self.context["request"].user
        return MediaPublishForm(user, instance=self.instance or Media(state=get_default_state(user)))

    def validate_state(self, value):
        try:
            return self._publish_form().fields["state"].clean(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)

    def validate_category_uids(self, value):
        available = self._publish_form().fields["category"].queryset
        categories = []
        for identifier in value:
            category = available.filter(uid=identifier).first() or available.filter(title=identifier).first()
            if category is None:
                raise serializers.ValidationError(f"Category not available: {identifier}")
            categories.append(category)
        return categories

    def validate_owner(self, value):
        user = self.context["request"].user
        if not is_mediacms_editor(user):
            raise serializers.ValidationError("Only editors can set owner")
        if not User.objects.filter(username=value).exists():
            raise serializers.ValidationError("User not found")
        return value

    def validate(self, attrs):
        user = self.context["request"].user
        if self.instance and not (user.has_owner_access_to_media(self.instance) or is_mediacms_editor(user)):
            if self._changes_owner_only_fields(attrs):
                raise PermissionDenied("Only the owner of the media can change state, categories or allow_download")
        return attrs

    def _changes_owner_only_fields(self, attrs):
        instance = self.instance
        if "state" in attrs and attrs["state"] != instance.state:
            return True
        if "allow_download" in attrs and attrs["allow_download"] != instance.allow_download:
            return True
        if "category_uids" in attrs:
            current = set(instance.category.values_list("pk", flat=True))
            if not {category.pk for category in attrs["category_uids"]} <= current:
                return True
        return False

    def _add_categories_and_tags(self, media, categories, tag_titles):
        media.category.add(*categories)
        for raw_title in tag_titles:
            title = get_alphanumeric_and_spaces(raw_title)[:100]
            if title:
                tag, _ = Tag.objects.get_or_create(title=title, defaults={"user": self.context["request"].user})
                media.tags.add(tag)

    def create(self, validated_data):
        categories = validated_data.pop("category_uids", [])
        tag_titles = validated_data.pop("tag_titles", [])
        state = validated_data.pop("state", None)
        owner = validated_data.pop("owner", None)
        if owner:
            validated_data["user"] = User.objects.get(username=owner)

        media = super().create(validated_data)
        if state and is_media_allowed_type(media):
            media.state = state
            media.save(update_fields=["state", "listable"])
        self._add_categories_and_tags(media, categories, tag_titles)
        return media

    def update(self, instance, validated_data):
        categories = validated_data.pop("category_uids", [])
        tag_titles = validated_data.pop("tag_titles", [])
        owner = validated_data.pop("owner", None)

        media = super().update(instance, validated_data)
        if owner:
            change_media_owner(media.id, User.objects.get(username=owner))
            media.refresh_from_db()
        self._add_categories_and_tags(media, categories, tag_titles)
        return media


class CategoriesInfoMixin(serializers.Serializer):
    categories_info = serializers.SerializerMethodField()

    def get_categories_info(self, obj):
        request = self.context.get("request")
        user = getattr(request, "user", None)

        if user and user.is_authenticated:
            accessible_rbac = set(user.get_rbac_categories_as_member().values_list("pk", flat=True))
        else:
            accessible_rbac = set()

        ret = []
        for cat in obj.category.all():
            if cat.is_rbac_category and cat.pk not in accessible_rbac:
                continue
            ret.append({"title": cat.title, "uid": cat.uid, "url": cat.get_absolute_url(), "is_lms_course": cat.is_lms_course})
        return ret


class SingleMediaSerializer(CategoriesInfoMixin, serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.username")
    url = serializers.SerializerMethodField()
    is_shared = serializers.SerializerMethodField()

    def get_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.get_absolute_url())

    def get_is_shared(self, obj):
        """Check if media has custom permissions or RBAC categories"""
        custom_permissions = obj.permissions.exists()
        rbac_categories = obj.category.filter(is_rbac_category=True).exists()
        return custom_permissions or rbac_categories

    class Meta:
        model = Media
        read_only_fields = (
            "friendly_token",
            "user",
            "add_date",
            "views",
            "media_type",
            "state",
            "duration",
            "encoding_status",
            "views",
            "likes",
            "dislikes",
            "reported_times",
            "size",
            "video_height",
            "is_reviewed",
        )
        fields = (
            "url",
            "user",
            "title",
            "description",
            "add_date",
            "edit_date",
            "media_type",
            "state",
            "is_shared",
            "duration",
            "thumbnail_url",
            "poster_url",
            "thumbnail_time",
            "url",
            "sprites_url",
            "preview_url",
            "author_name",
            "author_profile",
            "author_thumbnail",
            "encodings_info",
            "encoding_status",
            "views",
            "likes",
            "dislikes",
            "reported_times",
            "user_featured",
            "original_media_url",
            "size",
            "video_height",
            "enable_comments",
            "categories_info",
            "is_reviewed",
            "edit_url",
            "tags_info",
            "hls_info",
            "license",
            "subtitles_info",
            "chapter_data",
            "ratings_info",
            "add_subtitle_url",
            "allow_download",
            "slideshow_items",
        )


class MediaSearchSerializer(CategoriesInfoMixin, serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    api_url = serializers.SerializerMethodField()

    def get_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.get_absolute_url())

    def get_api_url(self, obj):
        return self.context["request"].build_absolute_uri(obj.get_absolute_url(api=True))

    class Meta:
        model = Media
        fields = (
            "title",
            "author_name",
            "author_profile",
            "thumbnail_url",
            "add_date",
            "views",
            "description",
            "friendly_token",
            "duration",
            "url",
            "api_url",
            "media_type",
            "preview_url",
            "categories_info",
        )


class EncodeProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = EncodeProfile
        fields = ("name", "extension", "resolution", "codec", "description")


class CategorySerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.username")
    edit_url = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = (
            "title",
            "uid",
            "description",
            "is_global",
            "media_count",
            "user",
            "thumbnail_url",
            "is_lms_course",
            "edit_url",
        )

    def get_edit_url(self, obj):
        """Where this viewer may edit the category, or empty if they may not.

        Per viewer rather than a flag, so a listing cannot offer a link that leads to a
        redirect. The page checks again itself.
        """
        request = self.context.get("request")
        if request is None or not can_edit_category(request.user, obj):
            return ""
        return reverse("edit_category", args=[obj.uid])


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ("title", "media_count", "thumbnail_url")


class PlaylistSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.username")

    class Meta:
        model = Playlist
        read_only_fields = ("add_date", "user", "friendly_token")
        fields = ("id", "add_date", "title", "description", "user", "media_count", "url", "api_url", "thumbnail_url", "friendly_token")


class PlaylistDetailSerializer(serializers.ModelSerializer):
    user = serializers.ReadOnlyField(source="user.username")

    class Meta:
        model = Playlist
        read_only_fields = ("add_date", "user")
        fields = ("title", "add_date", "user_thumbnail_url", "description", "user", "media_count", "url", "thumbnail_url")


class CommentSerializer(serializers.ModelSerializer):
    author_profile = serializers.ReadOnlyField(source="user.get_absolute_url")
    author_name = serializers.ReadOnlyField(source="user.name")
    author_thumbnail_url = serializers.ReadOnlyField(source="user.thumbnail_url")

    class Meta:
        model = Comment
        read_only_fields = ("add_date", "uid")
        fields = (
            "add_date",
            "text",
            "parent",
            "author_thumbnail_url",
            "author_profile",
            "author_name",
            "media_url",
            "uid",
        )
