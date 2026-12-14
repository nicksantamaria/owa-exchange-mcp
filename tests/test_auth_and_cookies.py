"""Unit tests for interactive login cookie helpers and OWAClient cookie loading."""

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from exchange_mcp.login_cli import (
    filter_owa_cookies,
    format_cookies,
    has_owa_canary,
    is_on_owa_host,
    resolve_cookie_file,
    write_cookie_file,
)
from exchange_mcp.owa_client import OWAClient, SessionExpiredError


class TestLoginCliHelpers(unittest.TestCase):
    def test_is_on_owa_host_exact_match_and_case_insensitive(self):
        owa_url = "https://owa.example.com"
        self.assertTrue(is_on_owa_host("https://owa.example.com/owa/#path=/mail", owa_url))
        self.assertTrue(is_on_owa_host("https://OWA.EXAMPLE.COM/owa/", owa_url))
        self.assertFalse(
            is_on_owa_host(
                "https://login.microsoftonline.com/?redirect=https://owa.example.com/owa/",
                owa_url,
            )
        )
        self.assertFalse(is_on_owa_host("https://evil-owa.example.com/owa/", owa_url))
        self.assertFalse(is_on_owa_host("", owa_url))

    def test_filter_owa_cookies_excludes_idp_domains_and_deduplicates(self):
        raw_cookies = [
            {
                "name": "ESTSAUTH",
                "value": "idp-secret",
                "domain": ".login.microsoftonline.com",
                "path": "/",
            },
            {
                "name": "X-OWA-CANARY",
                "value": "root-canary",
                "domain": "owa.example.com",
                "path": "/",
            },
            {
                "name": "X-OWA-CANARY",
                "value": "owa-canary-specific",
                "domain": "owa.example.com",
                "path": "/owa",
            },
            {
                "name": "cadata",
                "value": "session-token",
                "domain": ".example.com",
                "path": "/",
            },
            {
                "name": "unrelated",
                "value": "nope",
                "domain": "notexample.com",
                "path": "/",
            },
            {
                "name": "evil",
                "value": "nope",
                "domain": "other.example.com",
                "path": "/",
            },
        ]

        filtered = filter_owa_cookies(raw_cookies, "https://owa.example.com")
        self.assertEqual(
            filtered,
            {
                "X-OWA-CANARY": "owa-canary-specific",
                "cadata": "session-token",
            },
        )
        self.assertTrue(has_owa_canary(filtered))

    def test_has_owa_canary_false_when_missing_or_empty(self):
        self.assertFalse(has_owa_canary({}))
        self.assertFalse(has_owa_canary({"X-OWA-CANARY": ""}))
        self.assertFalse(has_owa_canary({"cadata": "abc"}))

    def test_format_cookies(self):
        formatted = format_cookies({"X-OWA-CANARY": "abc=123", "cadata": "xyz"})
        self.assertEqual(formatted, "X-OWA-CANARY=abc=123\ncadata=xyz\n")
        self.assertEqual(format_cookies({}), "")

    def test_write_cookie_file_sets_0600_permissions(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "nested" / "session-cookies.txt"
            write_cookie_file(cookie_path, "X-OWA-CANARY=tok1\n")

            self.assertEqual(cookie_path.read_text(encoding="utf-8"), "X-OWA-CANARY=tok1\n")
            mode = stat.S_IMODE(os.stat(cookie_path).st_mode)
            self.assertEqual(mode, 0o600)

            # Even if permissions were widened, re-writing restores 0o600
            os.chmod(cookie_path, 0o644)
            write_cookie_file(cookie_path, "X-OWA-CANARY=tok2\n")
            mode = stat.S_IMODE(os.stat(cookie_path).st_mode)
            self.assertEqual(mode, 0o600)
            self.assertEqual(cookie_path.read_text(encoding="utf-8"), "X-OWA-CANARY=tok2\n")

    def test_resolve_cookie_file_precedence(self):
        with patch.dict(os.environ, {"EXCHANGE_COOKIE_FILE": "/tmp/from-env.txt"}, clear=False):
            self.assertEqual(resolve_cookie_file("/tmp/explicit.txt"), Path("/tmp/explicit.txt"))
            self.assertEqual(resolve_cookie_file(), Path("/tmp/from-env.txt"))

        with patch.dict(os.environ, {"EXCHANGE_COOKIE_FILE": ""}, clear=False):
            default_path = resolve_cookie_file()
            self.assertEqual(default_path.name, "session-cookies.txt")


class TestOWAClientCookies(unittest.TestCase):
    def test_load_cookies_valid(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "session-cookies.txt"
            cookie_path.write_text("X-OWA-CANARY=canary-123\ncadata=val=with=equals\n")

            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            client._load_cookies()

            self.assertTrue(client._loaded)
            self.assertEqual(client._canary, "canary-123")
            self.assertEqual(client._cookies["cadata"], "val=with=equals")
            self.assertEqual(client._session.cookies.get("X-OWA-CANARY"), "canary-123")

    def test_load_cookies_missing_file_raises_helpful_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "missing.txt"
            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            with self.assertRaises(SessionExpiredError) as ctx:
                client._load_cookies()

            msg = str(ctx.exception)
            self.assertIn("exchange-mcp-login", msg)
            self.assertIn("login.py", msg)

    def test_load_cookies_empty_file_raises(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "empty.txt"
            cookie_path.write_text("   \n")
            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            with self.assertRaises(SessionExpiredError) as ctx:
                client._load_cookies()

            self.assertIn("exchange-mcp-login", str(ctx.exception))

    def test_load_cookies_legacy_fernet_encrypted_file_raises(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "session-cookies.txt"
            cookie_path.write_text("gAAAAABmLegacyEncryptedTokenPayload==")

            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            with self.assertRaises(SessionExpiredError) as ctx:
                client._load_cookies()

            msg = str(ctx.exception)
            self.assertIn("exchange-mcp-login", msg)
            self.assertIn("login.py", msg)

    def test_reload_cookies_picks_up_updated_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "session-cookies.txt"
            cookie_path.write_text("X-OWA-CANARY=old-canary\ncadata=old-token\n")

            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            client._load_cookies()
            self.assertEqual(client._canary, "old-canary")

            # Simulate user re-running exchange-mcp-login in another terminal
            cookie_path.write_text("X-OWA-CANARY=new-canary\ncadata=new-token\n")
            client.reload_cookies()

            self.assertTrue(client._loaded)
            self.assertEqual(client._canary, "new-canary")
            self.assertEqual(client._cookies["cadata"], "new-token")
            self.assertEqual(client._session.cookies.get("X-OWA-CANARY"), "new-canary")

    def test_reload_cookies_preserves_in_memory_session_on_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "session-cookies.txt"
            cookie_path.write_text("X-OWA-CANARY=good-canary\ncadata=good-token\n")

            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            client._load_cookies()

            # Remove file and attempt reload; existing session must remain intact
            cookie_path.unlink()
            with self.assertRaises(SessionExpiredError):
                client.reload_cookies()

            self.assertTrue(client._loaded)
            self.assertEqual(client._canary, "good-canary")
            self.assertEqual(client._cookies["cadata"], "good-token")

    def test_request_reloads_cookies_after_401_and_succeeds(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cookie_path = Path(tmpdir) / "session-cookies.txt"
            cookie_path.write_text("X-OWA-CANARY=stale-canary\ncadata=stale\n")

            client = OWAClient(
                cookie_file=str(cookie_path),
                owa_url="https://owa.example.com",
            )
            client._load_cookies()

            # User refreshes cookies on disk while MCP server is running
            cookie_path.write_text("X-OWA-CANARY=fresh-canary\ncadata=fresh\n")

            expired_resp = MagicMock()
            expired_resp.status_code = 440
            expired_resp.cookies = {}
            expired_resp.headers = {}

            ok_resp = MagicMock()
            ok_resp.status_code = 200
            ok_resp.cookies = {}
            ok_resp.headers = {"Content-Type": "application/json"}
            ok_resp.json.return_value = {"Body": {"ResponseMessages": {"Items": [{"ok": True}]}}}

            with patch("requests.Session.post", side_effect=[expired_resp, ok_resp]):
                data = client.request("GetFolder", {})

            self.assertEqual(data["Body"]["ResponseMessages"]["Items"], [{"ok": True}])
            self.assertEqual(client._canary, "fresh-canary")


if __name__ == "__main__":
    unittest.main()
