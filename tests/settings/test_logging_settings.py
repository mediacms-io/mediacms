import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

AUTH_LOGGERS = ("users", "saml_auth", "identity_providers", "rbac", "cms.middleware")
AUTH_CHILD_LOGGERS = ("users.models", "saml_auth.custom.views")

_SCRIPT = """
import json, os, sys, types
local_settings = types.ModuleType("cms.local_settings")
for key, value in json.loads(sys.argv[1]).items():
    setattr(local_settings, key, value)
sys.modules["cms.local_settings"] = local_settings
os.environ.setdefault("TESTING", "True")
import cms.settings as s
print(json.dumps(s.LOGGING))
"""

_EMIT_SCRIPT = """
import copy, json, logging, logging.config, os, sys, types
local_settings = types.ModuleType("cms.local_settings")
for key, value in json.loads(sys.argv[1]).items():
    setattr(local_settings, key, value)
sys.modules["cms.local_settings"] = local_settings
os.environ.setdefault("TESTING", "True")
import cms.settings as s

log_file, console_file = sys.argv[2], sys.argv[3]
names = json.loads(sys.argv[4])
cfg = copy.deepcopy(s.LOGGING)
cfg["handlers"]["file"]["filename"] = log_file
cfg["handlers"]["auth_file"]["filename"] = log_file
cfg["handlers"]["console"]["class"] = "logging.FileHandler"
cfg["handlers"]["console"]["filename"] = console_file
logging.config.dictConfig(cfg)
for name in names:
    logger = logging.getLogger(name)
    logger.warning("auth-warn[%s]", name)
    logger.info("auth-info[%s]", name)
logging.shutdown()
"""

CUSTOM_LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "loggers": {"django": {"handlers": ["null"], "level": "WARNING"}},
}


def _run_settings_script(script, args, env_vars):
    env = dict(os.environ, PYTHONPATH=BASE_DIR, **env_vars)
    env.setdefault("SECRET_KEY", "test")
    for name in ("LOGLEVEL", "DEVELOPMENT_MODE"):
        if name not in env_vars:
            env.pop(name, None)
    result = subprocess.run(
        [sys.executable, "-c", script, *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=BASE_DIR,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr or result.stdout)
    return result


def load_logging_with(overrides, **env_vars):
    result = _run_settings_script(_SCRIPT, [json.dumps(overrides)], env_vars)
    return json.loads(result.stdout.strip().splitlines()[-1])


def emit_to_temp_handlers(overrides, logger_names, **env_vars):
    with tempfile.TemporaryDirectory(prefix="mediacms-auth-logs-") as tmp:
        log_file = os.path.join(tmp, "debug.log")
        console_file = os.path.join(tmp, "console.log")
        _run_settings_script(
            _EMIT_SCRIPT,
            [json.dumps(overrides), log_file, console_file, json.dumps(list(logger_names))],
            env_vars,
        )
        with open(log_file) as fh:
            file_text = fh.read()
        with open(console_file) as fh:
            console_text = fh.read()
    return file_text, console_text


class LoggingSettingsTests(unittest.TestCase):
    def test_default_level_is_warning(self):
        logging_config = load_logging_with({})
        self.assertEqual(logging_config["handlers"]["file"]["level"], "ERROR")
        self.assertEqual(logging_config["handlers"]["console"]["level"], "WARNING")
        self.assertEqual(logging_config["root"]["level"], "WARNING")
        self.assertEqual(logging_config["root"]["handlers"], ["file", "console"])

    def test_loglevel_env_only_changes_console(self):
        logging_config = load_logging_with({}, LOGLEVEL="info")
        self.assertEqual(logging_config["handlers"]["console"]["level"], "INFO")
        self.assertEqual(logging_config["root"]["level"], "INFO")
        self.assertEqual(logging_config["handlers"]["file"]["level"], "ERROR")

    def test_loglevel_in_local_settings_is_honored(self):
        logging_config = load_logging_with({"LOGLEVEL": "debug"})
        self.assertEqual(logging_config["handlers"]["console"]["level"], "DEBUG")
        self.assertEqual(logging_config["root"]["level"], "DEBUG")
        self.assertEqual(logging_config["handlers"]["file"]["level"], "ERROR")

    def test_no_sql_logging(self):
        logging_config = load_logging_with({"DEBUG": True}, LOGLEVEL="DEBUG")
        self.assertNotIn("django.db.backends", logging_config["loggers"])
        self.assertEqual(logging_config["loggers"]["django"]["handlers"], [])

    def test_auth_loggers_use_a_warning_file_handler(self):
        logging_config = load_logging_with({})
        self.assertEqual(logging_config["handlers"]["auth_file"]["level"], "WARNING")
        self.assertEqual(logging_config["handlers"]["auth_file"]["filename"], logging_config["handlers"]["file"]["filename"])
        self.assertEqual(logging_config["handlers"]["file"]["filters"], ["skip_auth_loggers"])
        self.assertEqual(set(AUTH_LOGGERS), set(logging_config["loggers"]) - {"django"})
        for name in AUTH_LOGGERS:
            logger = logging_config["loggers"][name]
            self.assertEqual(logger["handlers"], ["auth_file"])
            self.assertEqual(logger["level"], "DEBUG")
            self.assertTrue(logger["propagate"])

    def test_auth_file_stays_at_warning_when_loglevel_is_info(self):
        logging_config = load_logging_with({}, LOGLEVEL="info")
        self.assertEqual(logging_config["handlers"]["auth_file"]["level"], "WARNING")
        self.assertEqual(logging_config["handlers"]["file"]["level"], "ERROR")
        for name in AUTH_LOGGERS:
            self.assertEqual(logging_config["loggers"][name]["level"], "DEBUG")

    def test_local_logging_override_is_kept(self):
        self.assertEqual(load_logging_with({"LOGGING": CUSTOM_LOGGING, "DEBUG": True}), CUSTOM_LOGGING)

    def test_auth_warnings_reach_the_file_and_console_and_info_does_not(self):
        names = AUTH_LOGGERS + AUTH_CHILD_LOGGERS
        file_text, console_text = emit_to_temp_handlers({}, names)
        for name in names:
            self.assertIn(f"auth-warn[{name}]", file_text)
            self.assertNotIn(f"auth-info[{name}]", file_text)
            self.assertIn(f"auth-warn[{name}]", console_text)
            self.assertNotIn(f"auth-info[{name}]", console_text)
        self.assertEqual(file_text.count("auth-warn[users.models]"), 1)
        self.assertNotIn("auth-warn[files.helpers]", file_text)

    def test_auth_info_reaches_the_console_when_loglevel_allows(self):
        names = AUTH_LOGGERS + AUTH_CHILD_LOGGERS
        file_text, console_text = emit_to_temp_handlers({}, names, LOGLEVEL="info")
        for name in names:
            self.assertIn(f"auth-warn[{name}]", file_text)
            self.assertNotIn(f"auth-info[{name}]", file_text)
            self.assertIn(f"auth-warn[{name}]", console_text)
            self.assertIn(f"auth-info[{name}]", console_text)
            self.assertEqual(console_text.count(f"auth-warn[{name}]"), 1)
            self.assertEqual(file_text.count(f"auth-warn[{name}]"), 1)
