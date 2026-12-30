import json
import logging
import os
import re
import smtplib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import EmailMessage
from django.http import HttpResponse, HttpResponsePermanentRedirect, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import is_valid_path
from django.utils.html import mark_safe, strip_tags
from django.utils.html import strip_tags
from django.views.decorators.csrf import csrf_exempt

from cms.version import VERSION
from files.methods import get_interactive_email_connection, user_allowed_to_upload
from users.models import User

from .. import helpers
from ..forms import (
    CategoryForm,
    ContactForm,
    EditSubtitleForm,
    MediaMetadataForm,
    MediaPublishForm,
    ReplaceMediaForm,
    SubtitleForm,
    WhisperSubtitlesForm,
)
from ..frontend_translations import translate_string
from ..helpers import get_alphanumeric_and_spaces
from ..methods import (
    can_edit_category,
    can_transcribe_video,
    create_video_trim_request,
    get_user_or_session,
    handle_video_chapters,
    is_media_allowed_type,
    is_mediacms_editor,
)
from ..models import Category, Media, Page, Playlist, Subtitle, Tag, VideoTrimRequest
from ..tasks import save_user_action, video_trim_task

logger = logging.getLogger(__name__)


def get_page(request, slug):
    context = {}
    page = Page.objects.filter(slug=slug).first()
    if page:
        context["page"] = page
    else:
        # This view is the catch-all for any single segment path, so it also
        # matches near misses like /admin or /swagger. Because the path then
        # resolves, CommonMiddleware never appends the trailing slash that
        # would reach the real view, so do it here instead.
        slashed = f"{request.path_info}/"
        if not request.path_info.endswith("/") and is_valid_path(slashed):
            return HttpResponsePermanentRedirect(slashed)
        # Otherwise carry a real 404 status: returning 200 here would mask
        # every unknown URL as a valid page.
        return render(request, "404.html", context, status=404)
    return render(request, "cms/page.html", context)


@login_required
def record_screen(request):
    """Record screen view"""

    context = {}
    context["can_add"] = user_allowed_to_upload(request)
    can_upload_exp = settings.CANNOT_ADD_MEDIA_MESSAGE
    context["can_upload_exp"] = can_upload_exp

    return render(request, "cms/record_screen.html", context)


def about(request):
    """About view"""

    page = Page.objects.filter(slug="about").first()
    if page:
        context = {}
        context["page"] = page
        return render(request, "cms/page.html", context)

    context = {"VERSION": VERSION}
    return render(request, "cms/about.html", context)


def approval_required(request):
    """User needs approval view"""
    return render(request, "cms/user_needs_approval.html", {})


def setlanguage(request):
    """Set Language view"""

    context = {}
    return render(request, "cms/set_language.html", context)


@login_required
def add_subtitle(request):
    """Add subtitle view"""

    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")

    media = Media.objects.filter(friendly_token=friendly_token).first()
    if not media:
        return HttpResponseRedirect("/")

    if not (is_mediacms_editor(request.user) or request.user.has_contributor_access_to_media(media)):
        return HttpResponseRedirect("/")

    # Initialize variables
    form = None
    whisper_form = None
    show_whisper_form = can_transcribe_video(request.user)

    if request.method == "POST":
        if 'submit' in request.POST:
            form = SubtitleForm(media, request.POST, request.FILES, prefix="form")
            if form.is_valid():
                subtitle = form.save()
                try:
                    subtitle.convert_to_srt()
                    messages.add_message(request, messages.INFO, "Caption was added!")
                    return HttpResponseRedirect(subtitle.media.get_absolute_url())
                except Exception as e:  # noqa
                    subtitle.delete()
                    error_msg = "Invalid subtitle format. Use SubRip (.srt) or WebVTT (.vtt) files."
                    form.add_error("subtitle_file", error_msg)

        elif 'submit_whisper' in request.POST and show_whisper_form:
            whisper_form = WhisperSubtitlesForm(request.user, request.POST, instance=media, prefix="whisper_form")
            if whisper_form.is_valid():
                whisper_form.save()
                messages.add_message(request, messages.INFO, "Request for transcription was sent")
                return HttpResponseRedirect(media.get_absolute_url())

    # GET request or form invalid
    if form is None:
        form = SubtitleForm(media_item=media, prefix="form")

    if show_whisper_form and whisper_form is None:
        whisper_form = WhisperSubtitlesForm(request.user, instance=media, prefix="whisper_form")

    subtitles = media.subtitles.all()
    context = {"media_object": media, "form": form, "subtitles": subtitles, "whisper_form": whisper_form}
    return render(request, "cms/add_subtitle.html", context)


@login_required
def edit_subtitle(request):
    subtitle_id = request.GET.get("id", "").strip()
    action = request.GET.get("action", "").strip()
    if not subtitle_id:
        return HttpResponseRedirect("/")
    subtitle = Subtitle.objects.filter(id=subtitle_id).first()

    if not subtitle:
        return HttpResponseRedirect("/")

    if not (is_mediacms_editor(request.user) or request.user.has_contributor_access_to_media(subtitle.media)):
        return HttpResponseRedirect("/")

    context = {"subtitle": subtitle, "action": action}

    if action == "download":
        response = HttpResponse(subtitle.subtitle_file.read(), content_type="text/vtt")
        filename = subtitle.subtitle_file.name.split("/")[-1]

        if not filename.endswith(".vtt"):
            filename = f"{filename}.vtt"

        response["Content-Disposition"] = f"attachment; filename={filename}"  # noqa

        return response

    if request.method == "GET":
        form = EditSubtitleForm(subtitle)
        context["form"] = form
    elif request.method == "POST":
        confirm = request.GET.get("confirm", "").strip()
        if confirm == "true":
            messages.add_message(request, messages.INFO, "Caption was deleted")
            redirect_url = subtitle.media.get_absolute_url()
            subtitle.delete()
            return HttpResponseRedirect(redirect_url)
        form = EditSubtitleForm(subtitle, request.POST)
        subtitle_text = form.data["subtitle"]
        with open(subtitle.subtitle_file.path, "w") as ff:
            ff.write(subtitle_text)

        messages.add_message(request, messages.INFO, "Caption was edited")
        return HttpResponseRedirect(subtitle.media.get_absolute_url())
    return render(request, "cms/edit_subtitle.html", context)


def categories(request):
    """List categories view"""

    context = {}
    return render(request, "cms/categories.html", context)


def edit_category(request, uid):
    """Edit one category's title, description and thumbnail.

    A plain Django form rather than part of the single page app: it is used rarely, by
    administrators and group managers, and a server rendered form enforces who may open
    it in one place instead of two.
    """
    category = Category.objects.filter(uid=uid).first()
    if not category:
        return HttpResponseRedirect("/")

    if not can_edit_category(request.user, category):
        return HttpResponseRedirect(category.get_absolute_url())

    if request.method == "POST":
        form = CategoryForm(request.POST, request.FILES, instance=category, user=request.user)
        if form.is_valid():
            form.save()
            messages.add_message(request, messages.INFO, "Category was updated")
            return HttpResponseRedirect(category.get_absolute_url())
    else:
        form = CategoryForm(instance=category, user=request.user)

    return render(request, "cms/edit_category.html", {"form": form, "category": category})


def contact(request):
    """Contact view"""

    context = {}
    if request.method == "GET":
        form = ContactForm(request.user)
    else:
        form = ContactForm(request.user, request.POST)
        if form.is_valid():
            if request.user.is_authenticated:
                from_email = request.user.email
                name = request.user.name
            else:
                from_email = request.POST.get("from_email")
                name = request.POST.get("name")
            message = request.POST.get("message")

            title = f"[{settings.PORTAL_NAME}] - Contact form message received"

            msg = """
You have received a message through the contact form\n
Sender name: %s
Sender email: %s\n
\n %s
""" % (
                name,
                from_email,
                message,
            )
            email = EmailMessage(
                title,
                msg,
                settings.DEFAULT_FROM_EMAIL,
                settings.ADMIN_EMAIL_LIST,
                reply_to=[from_email],
                connection=get_interactive_email_connection(),
            )
            try:
                sent = email.send(fail_silently=False)
            except (OSError, smtplib.SMTPException, ValueError):
                logger.exception("Failed to send contact form email")
                context["error_msg"] = "Message could not be sent. Please try again later."
            else:
                if sent:
                    context["success_msg"] = "Message was sent! Thanks for contacting"
                else:
                    context["error_msg"] = "Message could not be sent. Please try again later."

    context["form"] = form
    return render(request, "cms/contact.html", context)


def history(request):
    """Show personal history view"""

    context = {}
    return render(request, "cms/history.html", context)


_TIMESTAMP_RE = re.compile(r'^(?:(\d+):)?([0-5]?\d):([0-5]?\d)(?:\.(\d{1,3}))?$')


def _timestamp_to_seconds(value):
    """Parse 'HH:MM:SS.mmm', 'MM:SS.mmm', etc., or a numeric value, into float seconds.

    Returns None if the value can't be parsed.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    match = _TIMESTAMP_RE.match(value.strip())
    if not match:
        return None
    hours = int(match.group(1)) if match.group(1) else 0
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis_str = match.group(4) or '0'
    millis = int(millis_str.ljust(3, '0'))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


@csrf_exempt
@login_required
def video_chapters(request, friendly_token):
    if not request.method == "POST":
        return HttpResponseRedirect("/")

    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (is_mediacms_editor(request.user) or request.user.has_contributor_access_to_media(media)):
        return HttpResponseRedirect("/")

    try:
        request_data = json.loads(request.body)
        data = request_data.get("chapters")
        if data is None:
            return JsonResponse({'success': False, 'error': 'Request must contain "chapters" array'}, status=400)
        if not isinstance(data, list):
            return JsonResponse({'success': False, 'error': '"chapters" must be an array'}, status=400)
        if len(data) > 200:
            return JsonResponse({'success': False, 'error': 'Too many chapters (max 200)'}, status=400)

        chapters = []
        for chapter_data in data:
            if not isinstance(chapter_data, dict):
                continue
            raw_start = chapter_data.get('startTime')
            raw_end = chapter_data.get('endTime')
            chapter_title = chapter_data.get('chapterTitle')

            start_seconds = _timestamp_to_seconds(raw_start)
            end_seconds = _timestamp_to_seconds(raw_end)
            if start_seconds is None or end_seconds is None:
                continue
            if start_seconds < 0 or end_seconds < 0 or start_seconds >= end_seconds:
                continue

            if not isinstance(chapter_title, str) or not chapter_title.strip():
                continue
            chapter_title = strip_tags(chapter_title).strip()[:500]
            if not chapter_title:
                continue

            chapters.append(
                {
                    'startTime': raw_start if isinstance(raw_start, str) else start_seconds,
                    'endTime': raw_end if isinstance(raw_end, str) else end_seconds,
                    'chapterTitle': chapter_title,
                }
            )
    except Exception as e:  # noqa
        return JsonResponse({'success': False, 'error': 'Request data must be a list of video chapters with startTime, endTime, chapterTitle'}, status=400)

    ret = handle_video_chapters(media, chapters)

    return JsonResponse(ret, safe=False)


@login_required
def edit_media(request):
    """Edit a media view"""

    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")
    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (request.user.has_contributor_access_to_media(media) or is_mediacms_editor(request.user)):
        return HttpResponseRedirect("/")

    if not is_media_allowed_type(media):
        return HttpResponseRedirect(media.get_absolute_url())

    if request.method == "POST":
        form = MediaMetadataForm(request.user, request.POST, request.FILES, instance=media)
        if form.is_valid():
            media = form.save()
            for tag in media.tags.all():
                media.tags.remove(tag)
            if form.cleaned_data.get("new_tags"):
                for tag in form.cleaned_data.get("new_tags").split(","):
                    tag = get_alphanumeric_and_spaces(tag)
                    tag = tag[:100]
                    if tag:
                        try:
                            tag = Tag.objects.get(title=tag)
                        except Tag.DoesNotExist:
                            tag = Tag.objects.create(title=tag, user=request.user)
                        if tag not in media.tags.all():
                            media.tags.add(tag)
            messages.add_message(request, messages.INFO, translate_string(request.LANGUAGE_CODE, "Media was edited"))
            return HttpResponseRedirect(media.get_absolute_url())
    else:
        form = MediaMetadataForm(request.user, instance=media)
    return render(
        request,
        "cms/edit_media.html",
        {"form": form, "media_object": media, "add_subtitle_url": media.add_subtitle_url},
    )


@login_required
def publish_media(request):
    """Publish media"""

    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")
    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (request.user.has_contributor_access_to_media(media) or is_mediacms_editor(request.user)):
        return HttpResponseRedirect("/")

    if not (request.user.has_owner_access_to_media(media) or is_mediacms_editor(request.user)):
        messages.add_message(request, messages.INFO, translate_string(request.LANGUAGE_CODE, f"Permission to publish is not grated by the owner: {media.user.name}"))
        return HttpResponseRedirect(media.get_absolute_url())

    if request.method == "POST":
        form = MediaPublishForm(request.user, request.POST, request.FILES, instance=media, request=request)
        if form.is_valid():
            media = form.save()
            messages.add_message(request, messages.INFO, translate_string(request.LANGUAGE_CODE, "Media was edited"))
            return HttpResponseRedirect(media.get_absolute_url())
    else:
        form = MediaPublishForm(request.user, instance=media, request=request)

    return render(
        request,
        "cms/publish_media.html",
        {"form": form, "media_object": media, "add_subtitle_url": media.add_subtitle_url},
    )


@login_required
def replace_media(request):
    """Replace media file"""

    if not getattr(settings, 'ALLOW_MEDIA_REPLACEMENT', False):
        return HttpResponseRedirect("/")

    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")
    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (request.user.has_contributor_access_to_media(media) or is_mediacms_editor(request.user)):
        return HttpResponseRedirect("/")

    if not is_media_allowed_type(media):
        return HttpResponseRedirect(media.get_absolute_url())

    if request.method == "POST":
        form = ReplaceMediaForm(media, request.POST, request.FILES)
        if form.is_valid():
            new_media_file = form.cleaned_data.get("new_media_file")

            media.encodings.all().delete()

            if media.thumbnail:
                helpers.rm_file(media.thumbnail.path)
                media.thumbnail = None
            if media.poster:
                helpers.rm_file(media.poster.path)
                media.poster = None
            if media.uploaded_thumbnail:
                helpers.rm_file(media.uploaded_thumbnail.path)
                media.uploaded_thumbnail = None
            if media.uploaded_poster:
                helpers.rm_file(media.uploaded_poster.path)
                media.uploaded_poster = None
            if media.sprites:
                helpers.rm_file(media.sprites.path)
                media.sprites = None
            if media.preview_file_path:
                helpers.rm_file(media.preview_file_path)
                media.preview_file_path = ""

            if media.hls_file:
                hls_dir = os.path.dirname(media.hls_file)
                helpers.rm_dir(hls_dir)
                media.hls_file = ""

            media.media_file = new_media_file

            media.listable = False
            media.state = helpers.get_default_state(request.user)
            media.save()

            messages.add_message(request, messages.INFO, translate_string(request.LANGUAGE_CODE, "Media file was replaced successfully"))
            return HttpResponseRedirect(media.get_absolute_url())
    else:
        form = ReplaceMediaForm(media)

    return render(
        request,
        "cms/replace_media.html",
        {"form": form, "media_object": media, "add_subtitle_url": media.add_subtitle_url},
    )


@login_required
def edit_chapters(request):
    """Edit chapters"""
    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")
    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (is_mediacms_editor(request.user) or request.user.has_contributor_access_to_media(media)):
        return HttpResponseRedirect("/")

    chapters_json = helpers.json_for_script(media.chapter_data)
    return render(
        request,
        "cms/edit_chapters.html",
        {
            "media_object": media,
            "add_subtitle_url": media.add_subtitle_url,
            "media_file_path": media.trim_video_url or helpers.url_from_path(media.media_file.path),
            "media_id": media.friendly_token,
            "chapters": chapters_json,
        },
    )


@csrf_exempt
@login_required
def trim_video(request, friendly_token):
    if not settings.ALLOW_VIDEO_TRIMMER:
        return JsonResponse({"success": False, "error": "Video trimming is not allowed"}, status=400)

    if not request.method == "POST":
        return HttpResponseRedirect("/")

    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (is_mediacms_editor(request.user) or request.user.has_contributor_access_to_media(media)):
        return HttpResponseRedirect("/")

    existing_requests = VideoTrimRequest.objects.filter(media=media, status__in=["initial", "running"]).exists()

    if existing_requests:
        return JsonResponse({"success": False, "error": "A trim request is already in progress for this video"}, status=400)

    try:
        data = json.loads(request.body)
        video_trim_request = create_video_trim_request(media, data)
        video_trim_task.delay(video_trim_request.id)
        ret = {"success": True, "request_id": video_trim_request.id}
        return JsonResponse(ret, safe=False, status=200)
    except Exception as e:  # noqa
        ret = {"success": False, "error": "Incorrect request data"}
        return JsonResponse(ret, safe=False, status=400)


@login_required
def edit_video(request):
    """Edit video"""

    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")
    media = Media.objects.filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponseRedirect("/")

    if not (is_mediacms_editor(request.user) or request.user.has_contributor_access_to_media(media)):
        return HttpResponseRedirect("/")

    if media.media_type not in ["video", "audio"]:
        messages.add_message(request, messages.INFO, "Media is not video or audio")
        return HttpResponseRedirect(media.get_absolute_url())

    if not settings.ALLOW_VIDEO_TRIMMER:
        messages.add_message(request, messages.INFO, "Video Trimmer is not enabled")
        return HttpResponseRedirect(media.get_absolute_url())

    # Check if there's a running trim request
    running_trim_request = VideoTrimRequest.objects.filter(media=media, status__in=["initial", "running"]).exists()

    if running_trim_request:
        messages.add_message(request, messages.INFO, "Video trim request is already running")
        return HttpResponseRedirect(media.get_absolute_url())

    media_file_path = media.trim_video_url

    if not media_file_path:
        messages.add_message(request, messages.INFO, "Media processing has not finished yet")
        return HttpResponseRedirect(media.get_absolute_url())

    if media.encoding_status in ["pending", "running"]:
        video_msg = "Media encoding hasn't finished yet. Attempting to show the original video file"
        messages.add_message(request, messages.INFO, video_msg)

    return render(
        request,
        "cms/edit_video.html",
        {"media_object": media, "add_subtitle_url": media.add_subtitle_url, "media_file_path": media_file_path},
    )


def embed_media(request):
    """Embed media view"""

    friendly_token = request.GET.get("m", "").strip()
    if not friendly_token:
        return HttpResponseRedirect("/")

    media = Media.objects.values("media_type").filter(friendly_token=friendly_token).first()

    if not media:
        return HttpResponse('This media no longer exists', status=404, content_type='text/plain; charset=utf-8')

    context = {}
    context["media"] = friendly_token
    context["media_type"] = media["media_type"]
    return render(request, "cms/embed.html", context)


def featured_media(request):
    """List featured media view"""

    context = {}
    return render(request, "cms/featured-media.html", context)


def index(request):
    """Index view"""

    context = {}
    return render(request, "cms/index.html", context)


def latest_media(request):
    """List latest media view"""

    context = {}
    return render(request, "cms/latest-media.html", context)


def liked_media(request):
    """List user's liked media view"""

    context = {}
    return render(request, "cms/liked_media.html", context)


@login_required
def manage_users(request):
    """List users management view"""

    if not is_mediacms_editor(request.user):
        return HttpResponseRedirect("/")

    context = {}
    return render(request, "cms/manage_users.html", context)


@login_required
def manage_media(request):
    """List media management view"""
    if not is_mediacms_editor(request.user):
        return HttpResponseRedirect("/")

    categories = Category.objects.all().order_by('title').values('uid', 'title')
    context = {'categories': helpers.json_for_script(list(categories))}
    return render(request, "cms/manage_media.html", context)


@login_required
def manage_comments(request):
    """List comments management view"""
    if not is_mediacms_editor(request.user):
        return HttpResponseRedirect("/")

    context = {}
    return render(request, "cms/manage_comments.html", context)


def members(request):
    """List members view"""

    if settings.CAN_SEE_MEMBERS_PAGE == "editors" and not is_mediacms_editor(request.user):
        return HttpResponseRedirect("/")

    if settings.CAN_SEE_MEMBERS_PAGE == "admins" and not request.user.is_superuser:
        return HttpResponseRedirect("/")

    context = {}
    return render(request, "cms/members.html", context)


def recommended_media(request):
    """List recommended media view"""

    context = {}
    return render(request, "cms/recommended-media.html", context)


def search(request):
    """Search view"""

    context = {}
    RSS_URL = f"/rss{request.environ.get('REQUEST_URI')}"
    context["RSS_URL"] = RSS_URL
    return render(request, "cms/search.html", context)


def sitemap(request):
    """Sitemap"""

    context = {}
    context["media"] = list(Media.objects.filter(listable=True).order_by("-add_date"))
    context["playlists"] = list(Playlist.objects.filter().order_by("-add_date"))
    context["users"] = list(User.objects.filter())
    return render(request, "sitemap.xml", context, content_type="application/xml")


def tags(request):
    """List tags view"""

    context = {}
    return render(request, "cms/tags.html", context)


def tos(request):
    """Terms of service view"""

    context = {}
    return render(request, "cms/tos.html", context)


@login_required
def upload_media(request):
    """Upload media view"""

    from allauth.account.forms import LoginForm

    form = LoginForm()
    context = {}
    context["form"] = form
    context["can_add"] = user_allowed_to_upload(request)
    can_upload_exp = settings.CANNOT_ADD_MEDIA_MESSAGE
    context["can_upload_exp"] = can_upload_exp

    return render(request, "cms/add-media.html", context)


def view_media(request):
    """View media view"""

    friendly_token = request.GET.get("m", "").strip()
    context = {}
    media = Media.objects.filter(friendly_token=friendly_token).first()
    if not media:
        context["media"] = None
        return render(request, "cms/media.html", context)

    context = {}
    context["media"] = friendly_token
    can_view = media.state != "private" or (request.user.is_authenticated and (request.user.has_member_access_to_media(media) or is_mediacms_editor(request.user)))
    if can_view:
        save_user_action.delay(get_user_or_session(request), friendly_token=friendly_token, action="watch")
    context["media_object"] = media if can_view else None

    context["CAN_DELETE_MEDIA"] = False
    context["CAN_EDIT_MEDIA"] = False
    context["CAN_DELETE_COMMENTS"] = False

    if request.user.is_authenticated:
        if request.user.has_contributor_access_to_media(media) or is_mediacms_editor(request.user):
            context["CAN_EDIT_MEDIA"] = True
            context["CAN_DELETE_COMMENTS"] = True

        if request.user == media.user or is_mediacms_editor(request.user):
            context["CAN_DELETE_MEDIA"] = True

    # in case media is video and is processing (eg the case a video was just uploaded)
    # attempt to show it (rather than showing a blank video player)
    if media.media_type == 'video':
        video_msg = None
        if media.encoding_status == "pending":
            video_msg = "Media encoding hasn't started yet. Attempting to show the original video file"
        if media.encoding_status == "running":
            video_msg = "Media encoding is under processing. Attempting to show the original video file"
        if video_msg and media.user == request.user:
            messages.add_message(request, messages.INFO, video_msg)

    context["is_media_allowed_type"] = is_media_allowed_type(media)
    return render(request, "cms/media.html", context)


def view_playlist(request, friendly_token):
    """View playlist view"""

    try:
        playlist = Playlist.objects.get(friendly_token=friendly_token)
    except Playlist.DoesNotExist:
        playlist = None

    context = {}
    context["playlist"] = playlist
    return render(request, "cms/playlist.html", context)
