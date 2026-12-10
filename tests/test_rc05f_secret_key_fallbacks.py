import json
import os
import subprocess
import sys
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.test import TestCase, override_settings
from django.test.client import Client


BASE_DIR = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

# Synthetic keys only (not real secrets).
OLD_SHORT_LEGACY = "old-short-synthetic-key-rc05f"
NEW_STRONG = "new-strong-synthetic-key-rc05f-0123456789abcdef-ABCDEFGHIJKLMN"
ALT_STRONG = "alt-strong-synthetic-key-rc05f-9876543210fedcba-NMLKJIHGFEDCBA"


def _run_settings_import(*, secret_key, fallbacks_raw=None, extra_env=None):
    env = os.environ.copy()
    # Keep production-mode branch in core.settings (not local import).
    env.pop("DJANGO_SETTINGS_MODULE", None)
    env["DJANGO_SETTINGS_MODULE"] = "core.settings"
    env["DJANGO_DEBUG"] = "False"
    env["DJANGO_SECRET_KEY"] = secret_key
    # Avoid side effects from dotenv/real env.
    for k in [
        "DJANGO_SECRET_KEY_FALLBACKS",
        "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT", "DATABASE_URL",
        "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET",
        "STRIPE_PUBLISHABLE_KEY", "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET",
        "STRIPE_BILLING_PORTAL_CONFIGURATION_ID", "WAHA_API_KEY", "RAILWAY_API_TOKEN",
        "RAILWAY_PROJECT_ID", "RAILWAY_WAHA_SERVICE_ID", "RAILWAY_WORKSPACE_ID",
        "gereigreja_email_password",
    ]:
        env.pop(k, None)
    env.setdefault("WAHA_BASE_URL", "http://localhost:3000")
    # Required by production-mode settings; synthetic non-secret placeholder.
    env.setdefault("gereigreja_email_password", "rc05f-synthetic-email-password")
    if fallbacks_raw is not None:
        env["DJANGO_SECRET_KEY_FALLBACKS"] = fallbacks_raw
    if extra_env:
        env.update(extra_env)
    code = (
        "import os, django; "
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE','core.settings'); "
        "django.setup(); "
        "from django.conf import settings; "
        "print('FALLBACKS=' + repr(settings.SECRET_KEY_FALLBACKS))"
    )
    return subprocess.run(
        [PYTHON, "-c", code],
        cwd=str(BASE_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


class SecretKeyFallbacksSettingsTests(TestCase):
    def test_new_strong_key_accepted_without_fallbacks(self):
        r = _run_settings_import(secret_key=NEW_STRONG)
        self.assertEqual(r.returncode, 0, r.stdout + "\n" + r.stderr)
        self.assertIn("FALLBACKS=[]", r.stdout)
        self.assertNotIn(NEW_STRONG, r.stdout + r.stderr)

    def test_short_primary_key_rejected_in_production_mode(self):
        r = _run_settings_import(secret_key=OLD_SHORT_LEGACY)
        self.assertNotEqual(r.returncode, 0)
        combined = r.stdout + "\n" + r.stderr
        self.assertIn("DJANGO_SECRET_KEY ausente ou insegura", combined)
        self.assertNotIn(OLD_SHORT_LEGACY, combined)

    def test_short_legacy_fallback_accepted_when_primary_is_strong(self):
        r = _run_settings_import(
            secret_key=NEW_STRONG,
            fallbacks_raw=json.dumps([OLD_SHORT_LEGACY]),
        )
        self.assertEqual(r.returncode, 0, r.stdout + "\n" + r.stderr)
        self.assertIn("FALLBACKS=['old-short-synthetic-key-rc05f']", r.stdout)
        # no secret values leaked in stderr
        self.assertNotIn(NEW_STRONG, r.stderr)
        self.assertNotIn(OLD_SHORT_LEGACY, r.stderr)

    def test_invalid_fallback_json_rejected_safely(self):
        bad = "{not-json"
        r = _run_settings_import(secret_key=NEW_STRONG, fallbacks_raw=bad)
        self.assertNotEqual(r.returncode, 0)
        combined = r.stdout + "\n" + r.stderr
        self.assertIn("DJANGO_SECRET_KEY_FALLBACKS inválida", combined)
        self.assertNotIn(bad, combined)
        self.assertNotIn(NEW_STRONG, combined)

    def test_invalid_fallback_shape_rejected_safely(self):
        bad = json.dumps({"k": "v"})
        r = _run_settings_import(secret_key=NEW_STRONG, fallbacks_raw=bad)
        self.assertNotEqual(r.returncode, 0)
        combined = r.stdout + "\n" + r.stderr
        self.assertIn("DJANGO_SECRET_KEY_FALLBACKS inválida", combined)
        self.assertNotIn(NEW_STRONG, combined)


class SecretKeyFallbacksBehaviorTests(TestCase):
    def test_old_session_remains_authenticated_after_rotation(self):
        User = get_user_model()
        user = User.objects.create_user(username="rc05f_user", password="SenhaSegura!123")
        client = Client()
        with override_settings(SECRET_KEY=OLD_SHORT_LEGACY, SECRET_KEY_FALLBACKS=[]):
            self.assertTrue(client.login(username="rc05f_user", password="SenhaSegura!123"))
            session_key = client.session.session_key
            self.assertTrue(session_key)

        # Rotate: new primary, old as fallback.
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[OLD_SHORT_LEGACY]):
            resp = client.get("/admin/login/")  # any request; auth middleware verifies session
            # user remains authenticated (not anonymous) - /admin/login/ redirects authed users or shows page;
            # check via session auth hash resolution by requesting a login-required path behavior.
            # Use get_user from auth directly through a request-like check:
            from django.contrib.auth import get_user
            # Build request with the same session
            from django.test import RequestFactory
            from django.contrib.sessions.middleware import SessionMiddleware
            rf = RequestFactory()
            request = rf.get("/")
            middleware = SessionMiddleware(lambda req: None)
            middleware.process_request(request)
            request.session = client.session
            request.user = None
            u = get_user(request)
            self.assertTrue(u.is_authenticated)
            self.assertEqual(u.pk, user.pk)

    def test_new_session_uses_new_key(self):
        User = get_user_model()
        user = User.objects.create_user(username="rc05f_user2", password="SenhaSegura!123")
        client = Client()
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[OLD_SHORT_LEGACY]):
            self.assertTrue(client.login(username="rc05f_user2", password="SenhaSegura!123"))
            # session hash is verifiable with new key and does not require fallback
            from django.contrib.auth import get_user
            from django.test import RequestFactory
            from django.contrib.sessions.middleware import SessionMiddleware
            rf = RequestFactory()
            request = rf.get("/")
            middleware = SessionMiddleware(lambda req: None)
            middleware.process_request(request)
            request.session = client.session
            request.user = None
            u = get_user(request)
            self.assertTrue(u.is_authenticated)
            # and it also verifies when only new key is configured
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[]):
            from django.contrib.auth import get_user
            from django.test import RequestFactory
            from django.contrib.sessions.middleware import SessionMiddleware
            rf = RequestFactory()
            request = rf.get("/")
            middleware = SessionMiddleware(lambda req: None)
            middleware.process_request(request)
            request.session = client.session
            request.user = None
            u = get_user(request)
            self.assertTrue(u.is_authenticated)

    def test_password_reset_token_old_key_verifiable_with_fallback(self):
        User = get_user_model()
        user = User.objects.create_user(username="rc05f_reset", email="r@example.com", password="SenhaSegura!123")
        with override_settings(SECRET_KEY=OLD_SHORT_LEGACY, SECRET_KEY_FALLBACKS=[]):
            token = default_token_generator.make_token(user)
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[OLD_SHORT_LEGACY]):
            self.assertTrue(default_token_generator.check_token(user, token))
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[]):
            self.assertFalse(default_token_generator.check_token(user, token))

    def test_signing_token_old_key_verifiable_with_fallback(self):
        payload = {"m": 1, "p": 2}
        with override_settings(SECRET_KEY=OLD_SHORT_LEGACY, SECRET_KEY_FALLBACKS=[]):
            signed = signing.dumps(payload, salt="rc05f-test")
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[OLD_SHORT_LEGACY]):
            self.assertEqual(signing.loads(signed, salt="rc05f-test"), payload)
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[]):
            with self.assertRaises(signing.BadSignature):
                signing.loads(signed, salt="rc05f-test")

    def test_timestamp_signer_old_key_rejected_without_fallback(self):
        with override_settings(SECRET_KEY=OLD_SHORT_LEGACY, SECRET_KEY_FALLBACKS=[]):
            token = signing.TimestampSigner(salt="rc05f-ts").sign("1|2|2026-12-09")
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[OLD_SHORT_LEGACY]):
            self.assertEqual(
                signing.TimestampSigner(salt="rc05f-ts").unsign(token, max_age=999999),
                "1|2|2026-12-09",
            )
        with override_settings(SECRET_KEY=NEW_STRONG, SECRET_KEY_FALLBACKS=[]):
            with self.assertRaises(signing.BadSignature):
                signing.TimestampSigner(salt="rc05f-ts").unsign(token, max_age=999999)
