# AGENTS.md

Guidance for AI coding agents working in this repository. For anything not covered here, see `docs/developers_docs.md` and `docs/admins_docs.md`. Both are large, so grep for the section you need instead of reading them whole.

## Where things live

- `cms/`: Django project and settings. `files/`: the main app (media, playlists, categories, encoding, Celery tasks).
- `frontend/src/`: React source. `frontend-tools/`: the video editor, chapters editor and video.js player.
- `static/`: built bundles mixed with hand-written assets. Never edit the built ones.
- `lms-plugins/`: the Moodle plugins. `lti/`, `rbac/`, `saml_auth/`, `identity_providers/`: LTI, group access and SSO.
- `tests/`: backend tests, grouped by area (`api/`, `models/`, `pages/`, ...). `frontend/tests/`: Jest tests.

## Development environment

```bash
docker compose -f docker-compose-dev.yaml up
```

- Django runs on http://localhost and the webpack dev server, with hot reload, on http://localhost:8088. The login is `admin` / `admin`.
- Run `manage.py`, pytest and other app commands inside the containers, not on the host: `docker compose -f docker-compose-dev.yaml exec -T web python manage.py <command>`.
- Python changes reload automatically. If Django stops after an error, run `docker compose -f docker-compose-dev.yaml restart web`.

## Frontend

- Edit the sources in `frontend/src/`, including styles in `frontend/src/static/css/` and the component `.scss` files. The bundles the build writes to `static/js/` and `static/css/` are overwritten on every build, so never edit them by hand.
- Don't include rebuilt bundles in a PR. They conflict with other PRs, so the maintainers rebuild and push them. If a maintainer asks for them, rebase on `main` and run `make build-frontend` just before pushing.
- Port 80 only serves built bundles. `make build-frontend` builds them, copies them into `static/` and restarts the web container.
- The video editor, chapters editor and video.js player are separate packages in `frontend-tools/`. Each builds with `yarn build:django` into `static/video_editor/`, `static/chapters_editor/` or `static/video_js/`.

## Tests and linting

```bash
make test             # backend, pytest in parallel
make test-frontend    # frontend, Jest
docker compose -f docker-compose-dev.yaml exec --env TESTING=True -T web pytest tests/path/to/test_file.py
```

- Tests run with `cms/test_settings.py`, where Celery tasks run eagerly and the cache is local.
- Network access to external hosts is blocked during tests, so don't write tests that depend on external services.
- A new API endpoint or permission change needs tests in `tests/api/`: anonymous access (401/403), a user seeing only their own objects, and unknown ids.
- Python code is checked by pre-commit (black, isort, flake8). Run `pre-commit run --all-files` before committing.

## Settings

- Defaults live in `cms/settings.py`. An installation overrides them in `cms/local_settings.py`, never by editing `settings.py`.
- In Docker, the entrypoint copies `deploy/docker/local_settings.py` over `cms/local_settings.py` on every start, so edit that copy instead.
- Settings changes take effect after restarting the web and Celery containers.

## Translations

When you add a translatable string, follow all of these steps. PRs that skip them won't be accepted.

1. Mark the string: `translateString("...")` in React, `{{ "..." | custom_translate:LANGUAGE_CODE }}` in Django templates.
2. Add it to `files/frontend_translations/en.py`.
3. Run `python manage.py process_translations` inside the web container. It adds the string to every language file.

## Code changes

- Keep a PR to the task it is about. Changes unrelated to it, such as refactors, renames, reformatting or drive-by fixes, won't be accepted. Open a separate PR for them.
- Don't add abstractions the change doesn't need. Use or extend the existing code instead of adding new helpers, classes, layers or files, and follow the patterns already used around the code you change.
- Only add a comment when it explains something that isn't visible from the code itself, such as why something is done or a non-obvious constraint. Comments that restate what the code does, narrate the change or label obvious steps, the kind LLMs tend to add, won't be accepted. Keep a comment to one line, and put longer reasoning in the PR description.
- Don't add code that has no effect, such as defaults for template variables that already render as false when missing, a `try/except` that can't fail, or a permission class that is already true for every request it covers. Check how the existing code behaves before guarding it.
- Reproduce a bug before fixing it, and confirm the change fixes it. For pointer or touch behavior, test on a touchscreen Windows laptop (mouse and touch), iOS Safari, Android Chrome and a normal desktop. `detectMobile()` is true on any device with touch support.

## Commits and pull requests

- PR titles follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `perf:`, `test:`, `style:`, `depr:`), and CI checks them. PRs are squash-merged, so the title becomes the commit and the changelog entry.
- semantic-release manages releases, `CHANGELOG.md` and the version in `package.json` and `cms/version.py`. Don't edit them.
- The AI assistance disclosure and the attestation in the PR template are statements by the human submitter. An agent must never fill them in.
- Keep PR descriptions and comments short. Say what changed and why, and for a bug fix the actual root cause. Don't retell the diff.
- When replying to an issue, for a bug give the likely causes and one or two things to try. For a feature request, one sentence plus up to three questions.
