# Administrators documentation

## Table of contents
- [1. Welcome](#1-welcome)
- [3. Docker Installation](#3-docker-installation)
- [4. Docker Deployment options](#4-docker-deployment-options)
- [5. Configuration](#5-configuration)
- [6. Manage pages](#6-manage-pages)
- [7. Django admin dashboard](#7-django-admin-dashboard)
- [8. On portal workflow](#8-on-portal-workflow)
- [9. On user roles](#9-on-user-roles)
- [10. Adding languages for Captions and subtitles](#10-adding-languages-for-captions-and-subtitles)
- [11. Add/delete categories and tags](#11-adddelete-categories-and-tags)
- [12. Video transcoding](#12-video-transcoding)
- [13. How To Add A Static Page To The Sidebar](#13-how-to-add-a-static-page-to-the-sidebar)
- [14. Add Google Analytics](#14-add-google-analytics)
- [15. Debugging email issues](#15-debugging-email-issues)
- [16. Frequently Asked Questions](#16-frequently-asked-questions)
- [17. Cookie consent code](#17-cookie-consent-code)
- [18. Disable encoding and show only original file](#18-disable-encoding-and-show-only-original-file)
- [19. Rounded corners on videos](#19-rounded-corners)
- [20. Translations](#20-translations)
- [21. How to change the video frames on videos](#21-how-to-change-the-video-frames-on-videos)
- [22. Role-Based Access Control](#22-role-based-access-control)
- [23. SAML setup](#23-saml-setup)
- [24. Identity Providers setup](#24-identity-providers-setup)
- [25. Custom urls](#25-custom-urls)
- [26. Allowed files](#26-allowed-files)
- [27. User upload limits](#27-user-upload-limits)
- [28. Whisper Transcribe for Automatic Subtitles](#28-whisper-transcribe-for-automatic-subtitles)
- [29. Migrating from another platform](#29-migrating-from-another-platform)


## 1. Welcome
This page is created for MediaCMS administrators that are responsible for setting up the software, maintaining it and making modifications.


## 3. Docker Installation

## Installation
Install a recent version of [Docker](https://docs.docker.com/get-docker/), and [Docker Compose](https://docs.docker.com/compose/install/).

For Ubuntu systems this is:

```bash
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
```

Then run as root

```bash
git clone https://github.com/mediacms-io/mediacms
cd mediacms
```

The default option is to serve MediaCMS on all ips available of the server (including localhost).
If you want to explore more options (including setup of https with letsencrypt certificate) checkout [Docker deployment](/docs/admins_docs.md#4-docker-deployment-options) section for different docker-compose setups to use.

Run

```bash
docker compose up
```

This will download all MediaCMS related Docker images and start all containers. Once it finishes, MediaCMS will be installed and available on http://localhost or http://ip

A user admin has been created with random password, you should be able to see it at the end of migrations container, eg

```
migrations_1     | Created admin user with password: gwg1clfkwf
```

or if you have set the ADMIN_PASSWORD variable on docker-compose file you have used (example `docker-compose.yaml`), that variable will be set as the admin user's password

`Note`: if you want to use the automatic transcriptions, you have to do one of the following:
* either use the docker-compose.full.yaml, so in this case run `docker-compose -f docker-compose.yaml -f docker-compose.full.yaml up`
* or edit the docker-compose.yaml file and set the image for the celery_worker service as mediacms/mediacms:full instead of mediacms/mediacms:latest

Plus set variable `USE_WHISPER_TRANSCRIBE = True` in the settings.py file

### Update

Get latest MediaCMS image and stop/start containers

```bash
cd /path/to/mediacms/installation
docker pull mediacms/mediacms
docker compose down
docker compose up
```

### Custom nginx configuration

If you run MediaCMS behind your own nginx configuration instead of the one shipped in `deploy/docker/nginx_http_only.conf`, copy these blocks from that file when you update:

- `location = /_media_auth` and `location ~ ^/media/(encoded|hls)/(.*)$`: nginx asks Django whether the user may access protected media files.
- `location ~ ^/media/original/(.*)$`: the same check for original files. It serves only known media types inline. Any other file (html, svg, js...) is sent as a download, so an uploaded file cannot run scripts on the portal's domain.
- `location ^~ /_protected_pdf/`: an internal location that Django hands PDF responses to. Without it, PDFs fail to display on media pages.

### Update from version 2 to version 3
Version 3 is using Python 3.11 and PostgreSQL 15. If you are updating from an older version, that was using PostgreSQL 13, the automatic update will not work, as you will receive the following message when the PostgreSQL container starts:

```
db_1              | 2023-06-27 11:07:42.959 UTC [1] FATAL:  database files are incompatible with server
db_1              | 2023-06-27 11:07:42.959 UTC [1] DETAIL:  The data directory was initialized by PostgreSQL version 13, which is not compatible with this version 15.2.
```

At this point there are two options: either edit the Docker Compose file and make use of the existing postgres:13 image, or otherwise you have to perform the migration from postgresql 13 to version 15. More notes on https://github.com/mediacms-io/mediacms/pull/749

### Switching PostgreSQL Docker images (Debian/glibc vs Alpine/musl)

Changing the kind of Postgres server image is not a drop-in update for existing installations. This only affects sites whose data directory was created under one C library and later pointed at an image built on another.

Current MediaCMS Docker Compose files use Alpine-based Postgres tags such as `postgres:17.2-alpine`. Older installations often used a Debian/Ubuntu-based image (glibc). If you switch an existing glibc-backed volume to Alpine (musl), Postgres may spam logs with:

```
WARNING: database "mediacms" has no actual collation version, but a version was recorded
```

The data directory recorded a collation version from glibc; Alpine's musl-based image cannot supply a matching version. The warning is a collation mismatch, not a MediaCMS application bug, and it cannot be "fixed" by staying on the same volume while flipping image flavors.

**Option 1 — Keep the Debian/Ubuntu-based image (simplest and safest)**

Edit your docker-compose file and set the database image to the matching non-alpine tag (for example `postgres:17.2`). Leave the existing volume alone.

**Option 2 — Logical migration to Alpine**

1. Dump the database from the current (glibc) instance.
2. Start a fresh Alpine Postgres container with a **new empty** volume.
3. Restore the dump into the Alpine-based instance.

That rebuilds objects under Alpine collations and avoids the warning. New installs that start on Alpine are unaffected.

### Major PostgreSQL version upgrades

Postgres does not automatically upgrade an on-disk data directory when the server major version changes (see the version 2 → 3 notes above). Besides dump/restore, community helpers such as [pgautoupgrade](https://hub.docker.com/r/pgautoupgrade/pgautoupgrade) can automate upgrading the data directory across major versions; expect downtime of at least a few minutes. Always back up before any database image or version change.



## Configuration
Checkout the configuration docs here.


### Maintenance
Database is stored on `../postgres_data/` and uploaded media on `media_files/`.
Back up both locations before upgrades, and verify a restore before removing
the old copy. A PostgreSQL major-version change may require a database
migration; changing only the image tag can leave the data directory unusable.


## 4. Docker Deployment options

The mediacms image is built to use supervisord as the main process, which manages one or more services required to run mediacms. We can toggle which services are run in a given container by setting the environment variables below to `yes` or `no`:

* ENABLE_UWSGI
* ENABLE_NGINX
* ENABLE_CELERY_BEAT
* ENABLE_CELERY_SHORT
* ENABLE_CELERY_LONG
* ENABLE_MIGRATIONS

By default, all these services are enabled, but in order to create a scaleable deployment, some of them can be disabled, splitting the service up into smaller services.

Also see the `Dockerfile` for other environment variables which you may wish to override. Application settings, eg. `FRONTEND_HOST` can also be overridden by updating the `deploy/docker/local_settings.py` file.

To run, update the configs above if necessary, build the image by running `docker compose build`, then run `docker compose run`

### Simple Deployment, accessed as http://localhost

The main container runs migrations, mediacms_web, celery_beat, celery_workers (celery_short and celery_long services), exposed on port 80 supported by redis and postgres database.

 The FRONTEND_HOST in `deploy/docker/local_settings.py` is configured as http://localhost, on the docker host machine.

### Server with ssl certificate through letsencrypt service, accessed as https://my_domain.com
Before trying this out make sure the ip points to my_domain.com.

With this method [this deployment](../docker-compose-letsencrypt.yaml) is used.

Edit this file and set `VIRTUAL_HOST` as my_domain.com, `LETSENCRYPT_HOST` as my_domain.com, and your email on `LETSENCRYPT_EMAIL`

Edit `deploy/docker/local_settings.py` and set https://my_domain.com as `FRONTEND_HOST`

Now run `docker compose -f docker-compose-letsencrypt.yaml up`, when installation finishes you will be able to access https://my_domain.com using a valid Letsencrypt certificate!

### Advanced Deployment, accessed as http://localhost:8000

Here we can run 1 mediacms_web instance, with the FRONTEND_HOST in `deploy/docker/local_settings.py` configured as http://localhost:8000. This is bootstrapped by a single migrations instance and supported by a single celery_beat instance and 1 or more celery_worker instances. Redis and postgres containers are also used for persistence. Clients can access the service on http://localhost:8000, on the docker host machine. This is similar to [this deployment](../docker-compose.yaml), with a `port` defined in FRONTEND_HOST.

### Advanced Deployment, with reverse proxy, accessed as http://mediacms.io

Here we can use `jwilder/nginx-proxy` to reverse proxy to 1 or more instances of mediacms_web supported by other services as mentioned in the previous deployment. The FRONTEND_HOST in `deploy/docker/local_settings.py` is configured as http://mediacms.io, nginx-proxy has port 80 exposed. Clients can access the service on http://mediacms.io (Assuming DNS or the hosts file is setup correctly to point to the IP of the nginx-proxy instance). This is similar to [this deployment](../docker-compose-http-proxy.yaml).

### Advanced Deployment, with reverse proxy, accessed as https://localhost

The reverse proxy (`jwilder/nginx-proxy`) can be configured to provide SSL termination using self-signed certificates, letsencrypt or CA signed certificates (see: https://hub.docker.com/r/jwilder/nginx-proxy or [LetsEncrypt Example](https://www.singularaspect.com/use-nginx-proxy-and-letsencrypt-companion-to-host-multiple-websites/) ). In this case the FRONTEND_HOST should be set to https://mediacms.io. This is similar to [this deployment](../docker-compose-http-proxy.yaml).

### A Scaleable Deployment Architecture (Docker, Swarm, Kubernetes)

The architecture below generalises all the deployment scenarios above, and provides a conceptual design for other deployments based on kubernetes and docker swarm. It allows for horizontal scaleability through the use of multiple mediacms_web instances and celery_workers. For large deployments, managed postgres, redis and storage may be adopted.

![MediaCMS](images/architecture.png)


## 5. Configuration
Several options are available on `cms/settings.py`, most of the things that are allowed or should be disallowed are described there.

It is advisable to override any of them by adding it to `local_settings.py` .

In case of a docker compose installation, add to `deploy/docker/local_settings.py` . This will automatically overwrite `cms/local_settings.py` .

Any change needs restart of MediaCMS in order to take effect.

```bash
#systemctl restart mediacms
```

Docker Compose installation: edit `deploy/docker/local_settings.py`, make a change and restart MediaCMS containers

```bash
#docker compose restart web celery_worker celery_beat
```

### 5.1 Change portal logo

Find the default svg files for the white theme on `static/images/logo_dark.svg` and for the dark theme on `static/images/logo_light.svg`
You can specify new svg paths to override by editing the `PORTAL_LOGO_DARK_SVG` and `PORTAL_LOGO_LIGHT_SVG` variables in `settings.py`.

You can also use custom pngs, by setting the variables `PORTAL_LOGO_DARK_PNG` and `PORTAL_LOGO_LIGHT_PNG` in `settings.py`. The svg files have priority over png files, so if both are set, svg files will be used.

In any case, make sure the files are placed on the static/images folder.

### 5.2 Set global portal title

set `PORTAL_NAME`, eg

```
PORTAL_NAME = 'my awesome portal'
```

### 5.3 Control who can add media

By default `CAN_ADD_MEDIA = "all"` means that all registered users can add media. Other valid options are:

- **email_verified**, a user not only has to register an account but also verify the email (by clicking the link sent upon registration). Apparently email configuration need to work, otherise users won't receive emails.

- **advancedUser**, only users that are marked as advanced users can add media. Admins or MediaCMS managers can make users advanced users by editing their profile and selecting advancedUser.

### 5.4 What is the portal workflow

The `PORTAL_WORKFLOW` variable specifies what happens to newly uploaded media, whether they appear on listings (as the index page, or search)

- **public** is the default option and means that a media can appear on listings. If media type is video, it will appear once at least a task that produces an encoded version of the file has finished succesfully. For other type of files, as image/audio they appear instantly

- **private** means that newly uploaded content is private - only users can see it or MediaCMS editors, managers and admins. Those can also set the status to public or unlisted

- **unlisted** means that items are unlisted. However if a user visits the url of an unlisted media, it will be shown (as opposed to private)


### 5.5 Show or hide the Sign in button

to show button:
```
LOGIN_ALLOWED = True
```

to hide button:

```
LOGIN_ALLOWED = False
```

### 5.6 Show or hide the Register button

to show button:
```
REGISTER_ALLOWED = True
```

to hide button:

```
REGISTER_ALLOWED = False
```


### 5.7 Show or hide the upload media button

To show:

```
UPLOAD_MEDIA_ALLOWED = True
```

To hide:

```
UPLOAD_MEDIA_ALLOWED = False
```

### 5.8 Show or hide the actions buttons (like/dislike/report)

Make changes (True/False) to any of the following:

```
- CAN_LIKE_MEDIA = True  # whether the like media appears
- CAN_DISLIKE_MEDIA = True  # whether the dislike media appears
- CAN_REPORT_MEDIA = True  # whether the report media appears
- CAN_SHARE_MEDIA = True  # whether the share media appears
```

### 5.9 Show or hide the download option on a media

Edit `templates/config/installation/features.html` and set

```
download: false
```

### 5.10 Automatically hide media upon being reported

set a low number for variable `REPORTED_TIMES_THRESHOLD`
eg

```
REPORTED_TIMES_THRESHOLD = 2
```

once the limit is reached, media goes to private state and an email is sent to admins

### 5.11 Set a custom message on the media upload page

this message will appear below the media drag and drop form

```
PRE_UPLOAD_MEDIA_MESSAGE = 'custom message'
```

### 5.12 Set email settings

Set correct settings per provider. `EMAIL_USE_TLS` and `EMAIL_USE_SSL` are mutually exclusive — only set one of them to `True`.

STARTTLS example (typical port 587):

```
DEFAULT_FROM_EMAIL = 'info@mediacms.io'
EMAIL_HOST_PASSWORD = 'xyz'
EMAIL_HOST_USER = 'info@mediacms.io'
EMAIL_USE_TLS = True
EMAIL_USE_SSL = False
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_HOST = 'mediacms.io'
EMAIL_PORT = 587
ADMIN_EMAIL_LIST = ['info@mediacms.io']
EMAIL_TIMEOUT = 10
```

SSL example (typical port 465). You must set `EMAIL_USE_TLS = False` when enabling SSL:

```
DEFAULT_FROM_EMAIL = 'info@mediacms.io'
EMAIL_HOST_PASSWORD = 'xyz'
EMAIL_HOST_USER = 'info@mediacms.io'
EMAIL_USE_TLS = False
EMAIL_USE_SSL = True
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_HOST = 'mediacms.io'
EMAIL_PORT = 465
ADMIN_EMAIL_LIST = ['info@mediacms.io']
EMAIL_TIMEOUT = 10
```

`EMAIL_TIMEOUT` (seconds) is passed to the SMTP connection so a bad TLS/SSL handshake fails instead of hanging forever.

Most notification mail is queued through Celery (`short_tasks`). The site contact form, profile contact form, and authentication emails (password reset, email confirmation) send synchronously so users see a real success or failure message.

### 5.13 Disallow user registrations from specific domains

Set domains that are not valid for registration via this variable:

```
RESTRICTED_DOMAINS_FOR_USER_REGISTRATION = [
    'xxx.com', 'emaildomainwhatever.com']
```

Alternatively, allow only permitted domains to register.  This can be useful if you're using mediacms as a private service within an organization, and want to give free registration for those in the org, but deny registration from all other domains.  Setting this option bans all domains NOT in the list from registering.   Default is a blank list, which is ignored.   To disable, set to a blank list.
```
ALLOWED_DOMAINS_FOR_USER_REGISTRATION = [
	"private.com",
	"vod.private.com",
	"my.favorite.domain",
	"test.private.com"]
```

### 5.14 Require a review by MediaCMS editors/managers/admins

set value

```
MEDIA_IS_REVIEWED = False
```

any uploaded media now needs to be reviewed before it can appear to the listings.
MediaCMS editors/managers/admins can visit the media page and edit it, where they can see the option to mark media as reviewed. By default this is set to True, so all media don't require to be reviewed

### 5.15 Specify maximum number of media for a playlist

set a different threshold on variable `MAX_MEDIA_PER_PLAYLIST`

eg

```
MAX_MEDIA_PER_PLAYLIST = 14
```

### 5.16 Specify maximum size of a media that can be uploaded

change `UPLOAD_MAX_SIZE`.

default is 4GB

```
UPLOAD_MAX_SIZE = 800 * 1024 * 1000 * 5
```

### 5.17 Specify maximum size of comments

change `MAX_CHARS_FOR_COMMENT`

default:

```
MAX_CHARS_FOR_COMMENT = 10000
```

### 5.18 How many files to upload in parallel

set a different threshold for `UPLOAD_MAX_FILES_NUMBER`
default:

```
UPLOAD_MAX_FILES_NUMBER = 100
```

### 5.18 force users confirm their email upon registrations

default option for email confirmation is optional. Set this to mandatory in order to force users confirm their email before they can login

```
ACCOUNT_EMAIL_VERIFICATION = 'optional'
```

### 5.20 Rate limit account login attempts

after this number is reached

```
ACCOUNT_LOGIN_ATTEMPTS_LIMIT = 20
```

sets a timeout (in seconds)

```
ACCOUNT_LOGIN_ATTEMPTS_TIMEOUT = 5
```

### 5.21 Disallow user registration

set the following variable to False

```
USERS_CAN_SELF_REGISTER = True
```

### 5.22 Configure notifications

Global notifications that are implemented are controlled by the following options:

```
USERS_NOTIFICATIONS = {
    'MEDIA_ADDED': True,
}
```

If you want to disable notification for new media, set to False

Admins also receive notifications on different events, set any of the following to False to disable

```
ADMINS_NOTIFICATIONS = {
    'NEW_USER': True,
    'MEDIA_ADDED': True,
    'MEDIA_REPORTED': True,
}
```

- NEW_USER: a new user is added
- MEDIA_ADDED: a media is added
- MEDIA_REPORTED: the report for a media was hit

### 5.23 Configure only member access to media

- Make the portal workflow public, but at the same time set `GLOBAL_LOGIN_REQUIRED = True` so that only logged in users can see content.
- You can either set `REGISTER_ALLOWED = False` if you want to add members yourself or checkout options on "django-allauth settings" that affects registration in `cms/settings.py`. Eg set the portal invite only, or set email confirmation as mandatory, so that you control who registers.

### 5.24 Enable the sitemap

Whether or not to enable generation of a sitemap file at http://your_installation/sitemap.xml (default: False)

```
GENERATE_SITEMAP = False
```


### 5.25 Control who can add comments

By default `CAN_COMMENT = "all"` means that all registered users can add comment. Other valid options are:

- **email_verified**, a user not only has to register an account but also verify the email (by clicking the link sent upon registration). Apparently email configuration need to work, otherise users won't receive emails.

- **advancedUser**, only users that are marked as advanced users can add comment. Admins or MediaCMS managers can make users advanced users by editing their profile and selecting advancedUser.

### 5.26 Control whether anonymous users can list all users

By default, anonymous users can view the list of all users on the platform. To restrict this to authenticated users only, set:

```
ALLOW_ANONYMOUS_USER_LISTING = False
```

When set to False, only logged-in users will be able to access the user listing API endpoint.


### 5.27 Control who can see the members page

By default `CAN_SEE_MEMBERS_PAGE = "all"` means that all registered (logged-in) users can see the members page. Other valid options are:

- **anonymous**, anyone including non-registered users can view the page
- **editors**, only MediaCMS editors can view the page
- **admins**, only MediaCMS admins can view the page

For a working anonymous members experience, keep `ALLOW_ANONYMOUS_USER_LISTING = True` (the default) so the users listing API remains available to non-logged-in visitors. See section 5.26.


### 5.28 Configure user search fields

By default, when searching for users (e.g., in bulk actions modals or the users API), the search is performed on the user's name and username. You can configure this behavior using the `USER_SEARCH_FIELD` setting:

```
USER_SEARCH_FIELD = "name_username"  # Default - searches in name and username
```

To also include email addresses in the search and display them in the user interface:

```
USER_SEARCH_FIELD = "name_username_email"  # Searches in name, username, and email
```

When set to `"name_username_email"`:
- The user search will also match email addresses
- The email field will be returned in the API response
- Frontend components will display users as "Name - Email" instead of "Name - Username"

This setting is useful when you want to make it easier to find users by their email addresses, particularly in administrative interfaces like bulk action modals.


### 5.29 Require user approval on registration

By default, users do not require approval, so they can login immediately after registration (if registration is open). However, if the parameter `USERS_NEEDS_TO_BE_APPROVED` is set to `True`, they will first have to have their accounts approved by an administrator before they can successfully sign in.
Administrators can approve users through the following ways: 1. through Django administration, 2. through the users management page, 3. through editing the profile page directly. In all cases, set 'Is approved' to True.

### 5.30 Show or hide media count numbers on categories and tags pages

By default, the number of media items is displayed next to each category and tag on the `/categories` and `/tags` pages. To hide these numbers:

```
INCLUDE_LISTING_NUMBERS = False
```

To show the numbers (default behavior):

```
INCLUDE_LISTING_NUMBERS = True
```

This setting affects only the visual display on the categories and tags listing pages and does not impact the functionality of filtering by categories or tags.

### 5.31 Running behind a reverse proxy

Behind nginx, Apache or a load balancer, `REMOTE_ADDR` is the proxy's address, so all anonymous users look like one IP in the anonymous action counts (views, likes, reports). List the proxies in `local_settings.py` to use the real client IP:

```
TRUSTED_PROXIES = ['127.0.0.1', '10.0.0.0/8', 'fd00::/8']
```

Entries are IPs or CIDR ranges, IPv4 or IPv6. Invalid entries are ignored and logged once.

The client IP is taken from `X-Forwarded-For` only when the request comes from a trusted proxy. MediaCMS walks the header from right to left, skips trusted proxies and invalid entries, and uses the first address left. Ports are removed (`203.0.113.7:51234`, `[2001:db8::7]:443`). If there is no `X-Forwarded-For`, a valid `X-Real-IP` is used. Requests from other peers always use `REMOTE_ADDR`, so the headers can't be spoofed.

The proxy must send the headers, for example in nginx:

```
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Real-IP $remote_addr;
```

The Docker image sets `TRUSTED_PROXIES = ["127.0.0.1"]`, since gunicorn runs behind the bundled nginx. If another proxy sits in front of that nginx, add its address to `TRUSTED_PROXIES` in `deploy/docker/local_settings.py`.


## 6. Manage pages
to be written

## 7. Django admin dashboard

The Django admin index (`/admin/`) includes a Jazzmin dashboard with site metrics and deep links into changelists. Use the cards for triage, then finish the work with filters, inline edits, or the Actions dropdown.

The Health, Configuration, System and Database pages and the support bundle download show server details, so only superusers can open them. Other staff users get a 403 and do not see the links.

Admin UI language follows Django’s locale detection (language cookie, then browser `Accept-Language`, then `LANGUAGE_CODE`). Use the globe icon in the admin navbar to override the browser language; the choice is stored in the `django_language` cookie and also applies to the main site.

### Dashboard → changelist map

| Card | Opens | What to do next |
|------|--------|-----------------|
| Needs Review / Unreviewed | Media list with `is_reviewed=No` | Select rows → **Mark as reviewed**, or toggle **Is reviewed** inline and click Save |
| Reported Media | Media list with Reports = Has reports | Review the media, then **Clear reports** and/or **Set state: private/public** |
| Above Threshold | Media list with Reports = Above threshold | Same as above; these items may already have been auto-set to private |
| Recent reports | Media change page `#reports-tab` | Read **Extra info** (reason); triage via **Clear reports** / confirm actions |
| Pending user approvals | Users with `is_approved=No` (when enabled) | Select → **Approve selected users**, or toggle **Is approved** inline |
| Encoding queue | Media with Encoding queue = In queue | Monitor status; use **Generate missing encoding(s)** if needed |
| Channels / Categories / Playlists | Matching changelists | Inspect counts from the System section |
| Recent Report Clears | Media change page `#reports-tab` | Inspect recently cleared reports (`report_cleared` audit actions) |
| Recent confirmed reports | Media change page `#reports-tab` | Inspect recently confirmed reports (`report_confirmed` audit actions) |
| Recent Media Reviews | Media change page `#reports-tab` | Inspect recently approved/reviewed media (`media_reviewed` audit actions) |
| Most Commented / Most Disliked Media | Media change page | Triage high-engagement or contested media |
| Top Commenters / Likers / Dislikers / Reporters | User change page | Identify highly active users by comment and MediaAction counts |

### Media changelist moderation actions

Available from the Actions dropdown (requires change permission; **Clear reports** / report triage / delete-original are available to MediaCMS editors, managers, and superusers):

- Mark as reviewed / Mark as unreviewed
- Confirm reports: set private (hides from public listings; keeps report rows as evidence; owner can still view)
- Clear reports (deletes report actions and resets `reported_times`)
- Clear reports, keep private / Clear reports, set public
- Set state: public / private / unlisted
- Enable / disable download
- Enable / disable comments
- Feature / Unfeature
- Generate missing encoding(s) / Force re-encode
- Regenerate thumbnails / sprites / preview / HLS / Refresh derivatives
- Change owner (intermediate form; enter new username)
- Delete original media file (typed confirmation; encoding-success gate)

Boolean fields **Is reviewed**, **Featured**, **Allow download**, and **Enable comments** are also editable inline on the list. After changing them, use the list **Save** button. Visibility (`state`) is action-only so `listable` stays consistent with encoding and review status.

### Report triage workflow

1. Users report media → `reported_times` increments; at `REPORTED_TIMES_THRESHOLD` MediaCMS auto-sets **private**.
2. Admin reviews from Reported Media / Recent Reports.
3. Choose a path:
   - **Confirm reports: set private** — hide from public, keep reports for evidence
   - **Clear reports, keep private** — wipe reports, stay private
   - **Clear reports, set public** — wipe reports and restore public visibility
   - **Delete** the Media object (hard delete) if it must be removed entirely

Private still allows the owner (and editors / shares / RBAC) to open the media. There is no owner-blocking quarantine without schema changes.

### Delete original media file

Removes the uploaded source file from disk while keeping the Media row and encodings. Requirements before confirm:

- Media type is video or audio
- Original file exists on disk
- `encoding_status` is `success`
- At least one successful non-preview encoding exists
- No non-preview encodings are `pending` / `running` / `fail`

Confirmation page lists eligible vs blocked items. Type **`I am sure`** to proceed. After deletion, a moderation audit `MediaAction` with `action=original_deleted` is recorded. Re-encode / new thumbs / sprites / trim / transcription need the original and will fail until re-upload. EncodingAdmin also has **Retry failed encodings**.

### Filters, search, and sorting

- Media: filter by state, review, encoding, reports, media type, downloads, comments, category, channel, user; search title, uploader username, or friendly token; date hierarchy on upload date
- Media actions: filter by action type, date, and media; search includes report reason (`extra_info`)
- Comments: search text, uploader, and media title; filter by media/user; date hierarchy
- Users: filter by active/roles (and approval when required); deactivate/reactivate via Actions
- Encoding: search by media title/token; filter by media

### Related objects on Media / User / Playlist

Admin change pages expose relationships so you can navigate without guessing filters:

- **Media**: Jazzmin **Reports** tab with `reported_times` plus a table of report and moderation `MediaAction`s (`report`, `report_cleared`, `media_reviewed`, `media_unreviewed`, `original_deleted`) with drill-downs to each action/user. Separate inlines for comments (deletable), encodings, subtitles, and sharing permissions. A **Related objects** section links to filtered comments, encodings, actions/reports, trim/transcription requests, and lists playlists that include the media. Use **Clear reports** actions to reset open reports and `reported_times`.
- **Comments / encodings / actions / subtitles / trim / transcription**: media (and user where relevant) columns link to the parent change page; media filters accept deep links from Media.
- **Playlist**: membership is editable via a Playlist media inline (ordering + media).
- **User / Channel**: related links open filtered media, channels, playlists, or comments changelists (`?user__id__exact=` / `?channel__id__exact=`).

### Moderation audit events

Moderator workflows write additional `MediaAction` rows (not creatable via the public like/report API):

| Action | When |
|--------|------|
| `report_cleared` | Reports are cleared (admin Actions or API reset); `extra_info` summarizes count and reasons |
| `media_reviewed` | Media is marked reviewed (admin Actions, inline save, or editor API `type=review`) |
| `media_unreviewed` | Media is marked unreviewed |
| `original_deleted` | Original upload deleted from disk via admin action; `extra_info` notes filename |

Open `report` rows are still deleted on clear so `reported_times` and the reports API stay consistent; the `report_cleared` event is the audit trail.

### Notes

- There is no separate MediaReport model. Reports are `MediaAction` rows with `action=report` plus `Media.reported_times`.
- Clearing reports from admin is allowed for editors/managers (slightly broader than the public API, which is superuser-only).
- Public listings still require `state=public`, successful encoding, and `is_reviewed=True` (`listable`).

## 8. On portal workflow
Who can publish content, how content appears on public listings.Difference between statuses (private, unlisted, public)

## 9. On user roles
Differences over MediaCMS manager, MediaCMS editor, logged in user

## 10. Adding languages for Captions and subtitles
to be written

## 11. Add/delete categories and tags
Through the admin section - http://your_installation/admin/

A category's title, description and thumbnail can also be edited from the category page
itself, by a portal manager or, for an RBAC category, by a manager of its group.

The thumbnail a category shows on the listings is the first of these it has: an image
uploaded for it, a tile borrowed from its most viewed media, or `static/images/category_default.jpg`.
Replace that file to change the placeholder for the whole portal.

## 12. Video transcoding
Add / remove resolutions and profiles by modifying the database table of `Encode profiles` through https://your_installation/admin/files/encodeprofile/

For example, the `Active` state of any profile can be toggled to enable or disable it.

## 13. How To Add A Static Page To The Sidebar

### 1. Create your html page in templates/cms/
e.g. duplicate and rename about.html
```
sudo cp templates/cms/about.html templates/cms/volunteer.html
```

### 2. Create your css file in static/css/
```
touch static/css/volunteer.css
```

### 3. In your html file, update block headermeta to reflect your new page
```
{% block headermeta %}
<meta property="og:title" content="Volunteer - {{PORTAL_NAME}}">
<meta property="og:type" content="website">
<meta property="og:description" content="">
<meta name="twitter:card" content="summary">
<script type="application/ld+json">
{
	"@context": "https://schema.org",
	"@type": "BreadcrumbList",
	"itemListElement": [{
		"@type": "ListItem",
		"position": 1,
        "name": "{{PORTAL_NAME}}",
        "item": {
			"@type": "WebPage",
	        "@id": "{{FRONTEND_HOST}}"
	    }
    },
    {
		"@type": "ListItem",
		"position": 2,
        "name": "Volunteer",
        "item": {
			"@type": "VolunteerPage",
	        "@id": "{{FRONTEND_HOST}}/volunteer"
	    }
    }]
}
</script>
<link href="{% static "css/volunteer.css" %}" rel="stylesheet"/>
{% endblock headermeta %}
```

### 4. In your html file, update block innercontent to reflect your actual content
Write whatever you like.

### 5. In your css file, write matching styles for you html file.
Write whatever you like.

### 6. Add your view to files/views.py
```
def volunteer(request):
    """Volunteer view"""
    context = {}
    return render(request, "cms/volunteer.html", context)
```

### 7. Add your url pattern to files/urls.py
```
urlpatterns = [
    url(r"^$", views.index),
    url(r"^about", views.about, name="about"),
    url(r"^volunteer", views.volunteer, name="volunteer"),
```

### 8. Add your page to the left sidebar
To add a link to your page as a menu item in the left sidebar,
add the following code after the last line in _commons.js
```
/* Checks that a given selector has loaded. */
const checkElement = async selector => {
    while ( document.querySelector(selector) === null) {
      await new Promise( resolve =>  requestAnimationFrame(resolve) )
    }
    return document.querySelector(selector);
  };

/* Checks that sidebar nav menu has loaded, then adds menu item. */
checkElement('.nav-menu')
.then((element) => {
     (function(){
        var a = document.createElement('a');
        a.href = "/volunteer";
        a.title = "Volunteer";

        var s = document.createElement('span');
        s.className = "menu-item-icon";

        var icon = document.createElement('i');
        icon.className = "material-icons";
        icon.setAttribute("data-icon", "people");

        s.appendChild(icon);
        a.appendChild(s);

        var linkText = document.createTextNode("Volunteer");
        var t = document.createElement('span');

        t.appendChild(linkText);
        a.appendChild(t);

        var listItem = document.createElement('li');
        listItem.className = "link-item";
        listItem.appendChild(a);

        //if signed out use 3rd nav-menu
        var elem = document.querySelector(".nav-menu:nth-child(3) nav ul");
        var loc = elem.innerText;
        if (loc.includes("About")){
          elem.insertBefore(listItem, elem.children[2]);
        } else { //if signed in use 4th nav-menu
          elem = document.querySelector(".nav-menu:nth-child(4) nav ul");
          elem.insertBefore(listItem, elem.children[2]);
        }
    })();
});
```

### 9. Restart the mediacms web server
On docker:
```
sudo docker stop mediacms_web_1 && sudo docker start mediacms_web_1
```

Otherwise
```
sudo systemctl restart mediacms
```


## 14. Add Google Analytics
Instructions contributed by @alberto98fx

1. Create a file:

``` touch $DIR/mediacms/templates/tracking.html ```

2. Add the Gtag/Analytics script

3. Inside ``` $DIR/mediacms/templates/root.html``` you'll see a file like this one:

```
<head>
    {% block head %}

        <title>{% block headtitle %}{{PORTAL_NAME}}{% endblock headtitle %}</title>

        {% include "common/head-meta.html" %}

        {% block headermeta %}

        <meta property="og:title" content="{{PORTAL_NAME}}">
        <meta property="og:type" content="website">

        {%endblock headermeta %}

        {% block externallinks %}{% endblock externallinks %}

        {% include "common/head-links.html" %}

        {% block topimports %}{%endblock topimports %}

        {% include "config/index.html" %}

    {% endblock head %}

</head>
```

4. Add  ``` {% include "tracking.html" %} ``` at the end inside the section ```<head>```

5. If you are using Docker and didn't  mount the entire dir you need to bind a new volume:
```

    web:
    image: mediacms/mediacms:latest
    restart: unless-stopped
    ports:
      - "80:80"
    deploy:
      replicas: 1
    volumes:
      - ./templates/root.html:/home/mediacms.io/mediacms/templates/root.html
      - ./templates/tracking.html://home/mediacms.io/mediacms/templates/tracking.html

 ```

## 15. Debugging email issues
On the [Configuration](https://github.com/mediacms-io/mediacms/blob/main/docs/admins_docs.md#5-configuration) section of this guide we've see how to edit the email settings.
In case we are yet unable to receive email from MediaCMS, the following may help us debug the issue - in most cases it is an issue of setting the correct username, password, TLS/SSL option, or port.

Common pitfalls:
- Port 587 usually needs `EMAIL_USE_TLS = True` and `EMAIL_USE_SSL = False`
- Port 465 usually needs `EMAIL_USE_SSL = True` and `EMAIL_USE_TLS = False`
- Leaving both `EMAIL_USE_TLS` and `EMAIL_USE_SSL` as `True` raises an error (they are mutually exclusive)
- Connecting to port 465 with STARTTLS (TLS only) can hang until `EMAIL_TIMEOUT` expires

Enter the Django shell and inside the shell

```bash
from django.core.mail import EmailMessage
from django.conf import settings

settings.EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'

email = EmailMessage(
    'title',
    'msg',
    settings.DEFAULT_FROM_EMAIL,
    ['recipient@email.com'],
)
email.send(fail_silently=False)
```

You have the chance to either receive the email (in this case it will be sent to recipient@email.com) otherwise you will see the error.
For example, while specifying wrong password for my Gmail account I get

```
SMTPAuthenticationError: (535, b'5.7.8 Username and Password not accepted. Learn more at\n5.7.8  https://support.google.com/mail/?p=BadCredentials d4sm12687785wrc.34 - gsmtp')
```

## 15b. Logging levels

Errors are always written to `logs/debug.log`. Set the level of what is printed to the console, which is what `docker logs` shows, with the `LOGLEVEL` environment variable or in `local_settings.py` (`DEBUG`, `INFO`, `WARNING` or `ERROR`; default `WARNING`):

```
LOGLEVEL = "INFO"
```

The level applies to every logger, including MediaCMS apps and third-party libraries. `debug.log` stays at `ERROR` because it is not rotated. Django SQL queries are not logged. To see them, set `DEBUG = True` and add a `django.db.backends` logger at `DEBUG` in a custom `LOGGING`.

A `LOGGING` dict in `local_settings.py` replaces all of this and is used as is.

## 16. Frequently Asked Questions
Video is playing but preview thumbnails are not showing for large video files

Chances are that the sprites file was not created correctly.
The output of files.tasks.produce_sprite_from_video() function in this case is something like this

```
convert-im6.q16: width or height exceeds limit `/tmp/img001.jpg' @ error/cache.c/OpenPixelCache/3912.
```

Solution: edit file `/etc/ImageMagick-6/policy.xml` and set bigger values for the lines that contain width and height. For example

```
  <policy domain="resource" name="height" value="16000KP"/>
  <policy domain="resource" name="width" value="16000KP"/>
```

Newly added video files now will be able to produce the sprites file needed for thumbnail previews. To re-run that task on existing videos, enter the Django shell


```
root@8433f923ccf5:/home/mediacms.io/mediacms# source  /home/mediacms.io/bin/activate
root@8433f923ccf5:/home/mediacms.io/mediacms# python manage.py shell
Python 3.8.14 (default, Sep 13 2022, 02:23:58)
```

and run

```
In [1]: from files.models import Media
In [2]: from files.tasks import produce_sprite_from_video

In [3]: for media in Media.objects.filter(media_type='video', sprites=''):
   ...:     produce_sprite_from_video(media.friendly_token)
```

this will re-create the sprites for videos that the task failed.


## 17. Cookie consent code
On file `templates/components/header.html` you can find a simple cookie consent code. It is commented, so you have to remove the `{% comment %}` and `{% endcomment %}` lines in order to enable it. Or you can replace that part with your own code that handles cookie consent banners.

![Simple Cookie Consent](images/cookie_consent.png)

## 18. Disable encoding and show only original file
When videos are uploaded, they are getting encoded to multiple resolutions, a procedure called transcoding. Sometimes this is not needed and you only need to show the original file, eg when MediaCMS is running on a low capabilities server. To achieve this, edit settings.py and set

```
DO_NOT_TRANSCODE_VIDEO = True
```

This will disable the transcoding process and only the original file will be shown. Note that this will also disable the sprites file creation, so you will not have the preview thumbnails on the video player.

## 19. Rounded corners on videos

By default the video player and media items are now having rounded corners, on larger screens (not in mobile). If you don't like this change, set `USE_ROUNDED_CORNERS = False` in `local_settings.py`.



## 20. Translations

### 20.1 Set a default language

By default MediaCMS is available in a number of languages. To set the default language, edit `settings.py` and set LANGUAGE_CODE to the code of one of the languages.

Logged-in admins can also override the detected language from the globe menu in the Django admin navbar (Jazzmin `language_chooser`). That posts to `/i18n/setlang/` and sets the `django_language` cookie, which takes precedence over the browser language for both admin and the public site. The public site still has `/setlanguage` for the same cookie-based override.

### 20.2 Remove existing languages
To limit the number of languages that are shown as available, remove them from the LANGUAGES list in `settings.py` or comment them. Only what is there is shown.

### 20.3 Improve existing translation
To make improvements in existing translated content, in a language that is already translated, check the language by the code name in `files/frontend-translations/` and edit the corresponding file.

### 20.4 Add more content to existing translation
Not all text is translated, so at any time you may find strings missing that need to be added to the translation. The idea here is that

a) you made the text as translatable, in the code
b) you add the translated string

For a), you have to see if the string to be translated lives in the frontend directory (React app) or on the Django templates. There are examples for both.
1. the Django templates, which is found in templates/ dir. Have a look on `templates/cms/about.html` to see an example of how it is done
2. the frontend code (React), have a look how `translateString` is used in `frontend`


After the string is marked as translatable, add the string to `files/frontend-translations/en.py` first, and then run

```
python manage.py process_translations
```

In order to populate the string in all the languages. NO PR will be accepted if this procedure is not followed. You don't have to translate the string to all supported languages, but the command has to run and populate the existing dictionaries with the new strings for all languages. This ensures that there is no missing string to be translated in any language.

After this command is run, translate the string to the language you want. If the string to be translated lives in Django templates, you don't have to re-build the frontend. If the change lives in the frontend, you will have to re-build in order to see the changes. The Makefile command `make build-frontend` can help with this.


### 20.5 Add a new language and translate
To add a new language: add the language in settings.py, then add the file in `files/frontend-translations/`. Make sure you copy the initial strings by copying `files/frontend-translations/en.py` to it.

## 21. How to change the video frames on videos

By default while watching a video you can hover and see the small images named sprites that are extracted every 10 seconds of a video. You can change this number to something smaller by performing the following:

* edit ./frontend/src/static/js/components/media-viewer/VideoViewer/index.js and change `seconds: 10 ` to the value you prefer, eg 2.
* edit settings.py and set the same number for value SPRITE_NUM_SECS
* now you have to re-build the frontend: the easiest way is to run `make build-frontend`, which requires Docker

After that, newly uploaded videos will have sprites generated with the new number of seconds.



## 21b. Hover previews: gif to mp4

The small preview that plays when you hover a video used to be an animated gif and is now a
short mp4: a handful of clips sampled across the whole video rather than the opening seconds,
which makes it far more useful on a lecture, and a fraction of the size.

Both formats are recognised, so nothing has to change. A preview is identified by its encoding
profile being named `preview`, not by its extension, which is what lets a portal serve gifs
for old media and mp4 for new at the same time.

**On an existing installation**, migrating switches the profile over: new videos get an mp4
preview, and every gif already produced stays on disk and keeps being served. Nothing is
re-encoded and nothing is deleted.

**On a new installation** the fixture already has the mp4 profile active and the gif one
inactive, so only mp4 previews are ever made.

To finish the job on an existing installation and be rid of the gifs:

```bash
python manage.py upgrade_previews --dry-run          # list what would change
python manage.py upgrade_previews --token=AbCdEfGhI  # try one first
python manage.py upgrade_previews                    # all of them, one at a time
```

It encodes the mp4 before removing the gif, so a media that fails to encode keeps the preview
it has rather than losing both. Encoding runs in the command itself, one media at a time, on
purpose: `--async` hands them all to the `long_tasks` queue at once, which on a large library
is enough to bring a machine down. If you do use `--async`, the gifs are left in place and you
run the command again, without it, to clear them once the encodes have finished.

The frontend picks the player from the file extension, so a portal holding both formats needs
`make build-frontend` for the mp4 previews to render.

## 22. Role-Based Access Control

By default there are 3 statuses for any Media that lives on the system, public, unlisted, private. When RBAC support is added, a user that is part of a group has access to media that are published to one or more categories that the group is associated with. The workflow is this:


1. A Group is created
2. A Category is associated with the Group
3. A User is added to the Group

Now user can view the Media even if it is in private state. User also sees all media in Category page

When user is added to group, they can be set as Member, Contributor, Manager.

- Member: user can view media that are published on one or more categories that this group is associated with
- Contributor: besides viewing, user can also edit the Media in a category associated with this Group. They can also publish Media to this category
- Manager: same as Contributor for now

Use cases facilitated with RBAC:
- viewing a Media in private state: if RBAC is enabled, if user is Member on a Group that is associated with a Category, and the media is published to this Category, then user can view the media
- editing a Media: if RBAC is enabled, and user is Contributor to one or more Categories, they can publish media to these Categories as long as they are associated with one Group
- viewing all media of a category: if RBAC is enabled, and user visits a Category, they are able to see the listing of all media that are published in this category, independent of their state, provided that the category is associated with a group that the user is member of
- viewing all categories associated with groups the user is member of: if RBAC is enabled, and user visits the listing of categories, they can view all categories that are associated with a group the user is member

How to enable RBAC support:

```
USE_RBAC = True
```

on `local_settings.py` and restart the instance.


## 23. SAML setup
SAML authentication is supported along with the option to utilize the SAML response and do useful things as setting up the user role in MediaCMS or participation in groups.

To enable SAML support, edit local_settings.py and set the following options:

```
USE_RBAC = True
USE_SAML = True
USE_IDENTITY_PROVIDERS = True

USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True

SOCIALACCOUNT_ADAPTER = 'saml_auth.adapter.SAMLAccountAdapter'
SOCIALACCOUNT_PROVIDERS = {
    "saml": {
        "provider_class": "saml_auth.custom.provider.CustomSAMLProvider",
    }
}
```


To set a SAML provider:

- Step 1: Add SAML Identity Provider
1. Navigate to Admin panel
2. Select "Identity Provider"
3. Configure as follows:
   - **Provider**: saml
   - **Provider ID**: an ID for the provider
   - **IDP Config Name**: a name for the provider
   - **Client ID**: the identifier that is part of the login, and that is shared with the IDP.
   - **Site**: Set the default one

- Step 2: Add SAML Configuration
Select the SAML Configurations tab, create a new one and set:

1. **IDP ID**: Must be a URL
2. **IDP Certificate**: x509cert from your SAML provider
3. **SSO URL**:
4. **SLO URL**:
5. **SP Metadata URL**: The metadata URL that the IDP will utilize. This can be https://{portal}/saml/metadata and is autogenerated by MediaCMS
6. **SP Certificate** (optional): SP x509 certificate (PEM). Enables encrypted/signed SAML communication. If set, the SP Private Key must also be provided, and the certificate is published in the SP metadata so the IDP can encrypt assertions to MediaCMS.
7. **SP Private Key** (optional): SP private key (PEM). Used to sign AuthnRequests/LogoutRequests and to decrypt assertions encrypted by the IDP. Required if SP Certificate is provided.

- Step 3: Set other Options
1. **Email Settings**:
   - `verified_email`: When enabled, emails from SAML responses will be marked as verified
   - `Remove from groups`: When enabled, user is removed from a group after login, if they have been removed from the group on the IDP
2. **Global Role Mapping**: Maps the role returned by SAML (as set in the SAML Configuration tab) with the role in MediaCMS
3. **Group Role Mapping**: Maps the role returned by SAML (as set in the SAML Configuration tab) with the role in groups that user will be added
4. **Group mapping**: This creates groups associated with this IDP. Group ids as they come from SAML, associated with MediaCMS groups
5. **Category Mapping**: This maps a group id (from SAML response) with a category in MediaCMS

A full SAML deployment with [EntraID guide and troubleshooting steps is available here.](./saml_entraid_setup.md). This guide can be used as reference for other IDPs too.

## 24. Identity Providers setup

A separate Django app identity_providers has been added in order to facilitate a number of configurations related to different identity providers. If this is enabled, it gives the following options:

- allows to add an Identity Provider through Django admin, and set a number of mappings, as Group Mapping, Global Role mapping and more. While SAML is the only provider that can be added out of the box, any identity provider supported by django allauth can be added with minimal effort. If the response of the identity provider contains attributes as role, or groups, then these can be mapped to MediaCMS specific roles (advanced user, editor, manager, admin) and groups (rbac groups)
- saves SAML response logs after user is authenticated (can be utilized for other providers too)
- allows to specify a list of login options through the admin (eg system login, identity provider login)


to enable the identity providers, set the following setting on `local_settings.py`:


```
USE_IDENTITY_PROVIDERS = True
```

Visiting the admin, you will see the Identity Providers tab and you can add one.

## 25. Custom urls
To enable custom urls, set `ALLOW_CUSTOM_MEDIA_URLS = True` on settings.py or local_settings.py
This will enable editing the URL of the media, while editing a media. If the URL is already taken you get a message you cannot update this.

## 26. Allowed files
MediaCMS performs identification attempts on new file uploads and only allows certain file types specified in the `ALLOWED_MEDIA_UPLOAD_TYPES` setting. By default, only ["video", "audio", "image", "pdf"] files are allowed.

When a file is not identified as one of these allowed types, the file gets removed from the system and there's an entry indicating that this is not a supported media type.

If you want to change the allowed file types, edit the `ALLOWED_MEDIA_UPLOAD_TYPES` list in your `settings.py` or `local_settings.py` file. If 'all' is specified in this list, no check is performed and all files are allowed.

## 27. User upload limits
MediaCMS allows you to set a maximum number of media files that each user can upload. This is controlled by the `NUMBER_OF_MEDIA_USER_CAN_UPLOAD` setting in `settings.py` or `local_settings.py`. By default, this is set to 100 media items per user.

When a user reaches this limit, they will no longer be able to upload new media until they delete some of their existing content. This limit applies regardless of the user's role or permissions in the system.

To change the maximum number of uploads allowed per user, modify the `NUMBER_OF_MEDIA_USER_CAN_UPLOAD` value in your settings file:

```
NUMBER_OF_MEDIA_USER_CAN_UPLOAD = 5
```

## 28. Whisper Transcribe for Automatic Subtitles
MediaCMS can integrate with OpenAI's Whisper to automatically generate subtitles for your media files. This feature is useful for making your content more accessible.

### How it works
When the whisper transcribe task is triggered for a media file, MediaCMS runs the `whisper` command-line tool to process the audio and generate a subtitle file in VTT format. The generated subtitles are then associated with the media and are available under the "automatic" language option.

### Configuration

Transcription functionality is available only for the Docker installation. To enable this feature, you must either use the `docker-compose.full.yaml` file, as it contains an image with the necessary requirements, or you can also set that celery_worker service is usine mediacms:full image instead of mediacms:latest. Then you also have to set the setting: `USE_WHISPER_TRANSCRIBE = True` in your local_settings.py file.

By default, all users have the ability to send a request for a video to be transcribed, as well as transcribed and translated to English. If you wish to change this behavior, you can edit the `settings.py` file and set `USER_CAN_TRANSCRIBE_VIDEO=False`.

The transcription uses the base model of Whisper speech-to-text by default. However, you can change the model by editing the `WHISPER_MODEL` setting in `settings.py`.

## 29. Migrating from another platform

MediaCMS can import a whole portal from another video platform: the media files, the people
who own them, the categories they sit in, the captions, the play counts and whether each
item was public. It runs as a job you start, watch, pause and resume, and every imported
object is recorded so you can check the result afterwards or run it again to pick up what
changed. Only superusers can reach it, at **Migrations** in the top right menu.

Kaltura and YouTube are supported.

Each platform needs its own credentials, its own options and its own decisions, so the
details live per platform rather than in one generic page:

* [Kaltura migration](kaltura_migration.md)
* [YouTube migration](youtube_migration.md)
* [Panopto migration](panopto_migration.md)
