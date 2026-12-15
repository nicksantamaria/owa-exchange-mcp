"""Interactive headed-browser login CLI for Exchange OWA.

Opens a visible Chromium window via Playwright so the user can complete any
corporate SSO / MFA flow (Entra ID, Okta, Ping, ADFS, passkeys, number-matching
MFA, etc.) without storing passwords on disk or passing them through an LLM.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

DEFAULT_TIMEOUT_SECONDS = 300


def resolve_cookie_file(cookie_file: str | None = None) -> Path:
    """Resolve the session cookie file path, matching OWAClient defaults."""
    return Path(
        cookie_file
        or os.environ.get("EXCHANGE_COOKIE_FILE", "")
        or str(Path(__file__).parent.parent / "session-cookies.txt")
    )


def _normalize_host(url: str) -> str:
    """Return the lowercased hostname from a URL, or empty string if invalid."""
    parsed = urlparse(url)
    return (parsed.hostname or "").lower()


def is_on_owa_host(page_url: str, owa_url: str) -> bool:
    """Return True when *page_url* is on the exact same host as *owa_url*."""
    owa_host = _normalize_host(owa_url)
    page_host = _normalize_host(page_url)
    return bool(owa_host and page_host and page_host == owa_host)


def _cookie_matches_host(cookie_domain: str, owa_host: str) -> bool:
    """RFC 6265 domain-match check between a cookie domain and the OWA host."""
    if not cookie_domain:
        return True
    domain = cookie_domain.lstrip(".").lower()
    if not domain or not owa_host:
        return False
    return owa_host == domain or owa_host.endswith("." + domain)


def filter_owa_cookies(
    cookies: Iterable[dict],
    owa_url: str,
) -> dict[str, str]:
    """Filter Playwright cookie dicts to the OWA host and deduplicate by name.

    When multiple cookies share a name (e.g. different paths), the entry with
    the more specific (longer) path wins; ties keep the later entry.
    """
    owa_host = _normalize_host(owa_url)
    selected: dict[str, tuple[int, str]] = {}

    for cookie in cookies:
        name = cookie.get("name")
        value = cookie.get("value")
        if not name or value is None:
            continue

        domain = cookie.get("domain", "")
        if domain and not _cookie_matches_host(domain, owa_host):
            continue

        path = cookie.get("path", "") or ""
        specificity = len(path)
        prev = selected.get(name)
        if prev is None or specificity >= prev[0]:
            selected[name] = (specificity, str(value))

    return {name: val for name, (_, val) in selected.items()}


def format_cookies(cookies: dict[str, str]) -> str:
    """Format a name->value mapping as ``name=value`` lines."""
    if not cookies:
        return ""
    return "\n".join(f"{name}={value}" for name, value in cookies.items()) + "\n"


def has_owa_canary(cookies: dict[str, str]) -> bool:
    """Return True if a non-empty ``X-OWA-CANARY`` cookie is present."""
    return bool(cookies.get("X-OWA-CANARY"))


def write_cookie_file(cookie_file: Path, content: str) -> None:
    """Write cookies to *cookie_file* with strict ``0o600`` permissions."""
    cookie_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(
        str(cookie_file),
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
        0o600,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
    except Exception:
        raise
    # Ensure 0o600 even if the file previously existed with wider permissions
    os.chmod(cookie_file, 0o600)


def login(
    owa_url: str | None = None,
    cookie_file: str | Path | None = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> bool:
    """Open a headed Chromium window to OWA and save session cookies on sign-in.

    Returns True on success, False on timeout, cancellation, or error.
    """
    resolved_url = (owa_url or os.environ.get("EXCHANGE_OWA_URL", "")).strip().rstrip("/")
    if not resolved_url or not _normalize_host(resolved_url):
        print(
            "ERROR: EXCHANGE_OWA_URL is not set or invalid. "
            "Set EXCHANGE_OWA_URL (e.g. https://owa.example.com) or pass --owa-url.",
            file=sys.stderr,
        )
        return False

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "ERROR: playwright is not installed.\n"
            "Install it with:\n"
            "  pip install 'exchange-mcp-server[auth]' && playwright install chromium",
            file=sys.stderr,
        )
        return False

    target_cookie_file = (
        Path(cookie_file) if cookie_file is not None else resolve_cookie_file()
    )
    owa_entry_url = f"{resolved_url}/owa/"

    print(f"Opening browser to {owa_entry_url}", flush=True)
    print(
        f"Complete your corporate SSO / MFA sign-in in the browser window "
        f"(waiting up to {timeout}s)...",
        flush=True,
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()

        try:
            try:
                page.goto(owa_entry_url, wait_until="domcontentloaded", timeout=60000)
            except Exception as exc:
                # Redirect chains or slow corporate IdPs can interrupt initial goto;
                # continue polling as long as the browser window stays open.
                print(f"Initial navigation notice: {exc}", flush=True)

            deadline = time.monotonic() + timeout
            last_host = ""

            while time.monotonic() < deadline:
                if page.is_closed():
                    print("Browser window was closed before login completed.", file=sys.stderr)
                    return False

                try:
                    current_url = page.url
                    current_host = _normalize_host(current_url)
                    if current_host and current_host != last_host:
                        print(f"  Browser host: {current_host}", flush=True)
                        last_host = current_host

                    if is_on_owa_host(current_url, resolved_url):
                        raw_cookies = context.cookies([owa_entry_url])
                        owa_cookies = filter_owa_cookies(raw_cookies, resolved_url)

                        if has_owa_canary(owa_cookies):
                            # Give OWA a moment to finish settling any final cookies
                            try:
                                page.wait_for_load_state("domcontentloaded", timeout=5000)
                            except Exception:
                                pass
                            raw_cookies = context.cookies([owa_entry_url])
                            owa_cookies = filter_owa_cookies(raw_cookies, resolved_url)

                            write_cookie_file(
                                target_cookie_file,
                                format_cookies(owa_cookies),
                            )
                            print(
                                f"Login successful! Saved {len(owa_cookies)} OWA cookies to "
                                f"{target_cookie_file} (mode 0600).",
                                flush=True,
                            )
                            return True
                except Exception as exc:
                    err = str(exc).lower()
                    if "target closed" in err or "browser has been closed" in err:
                        print(
                            "Browser window was closed before login completed.",
                            file=sys.stderr,
                        )
                        return False
                    # Transient navigation errors while SSO redirects are expected

                time.sleep(1)

            print(
                f"ERROR: Timed out after {timeout}s waiting for OWA login to complete.",
                file=sys.stderr,
            )
            return False
        except KeyboardInterrupt:
            print("\nLogin cancelled.", file=sys.stderr)
            return False
        finally:
            try:
                browser.close()
            except Exception:
                pass


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="exchange-mcp-login",
        description=(
            "Sign in to Exchange OWA interactively in a Chromium browser window "
            "and save session cookies for the Exchange MCP server."
        ),
    )
    parser.add_argument(
        "--owa-url",
        default=None,
        help="Base URL of the OWA instance (default: EXCHANGE_OWA_URL env var).",
    )
    parser.add_argument(
        "--cookie-file",
        default=None,
        help=(
            "Path to write session cookies (default: EXCHANGE_COOKIE_FILE env var "
            "or session-cookies.txt next to the package)."
        ),
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"Seconds to wait for login completion (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for ``exchange-mcp-login`` and ``python3 login.py``."""
    args = build_parser().parse_args(argv)
    if args.timeout <= 0:
        print("ERROR: --timeout must be a positive integer.", file=sys.stderr)
        sys.exit(2)

    ok = login(
        owa_url=args.owa_url,
        cookie_file=args.cookie_file,
        timeout=args.timeout,
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
