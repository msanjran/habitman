"""Is there a newer habitman?

Used by the GUI (main menu note, switchable in settings) and by the release build (tag check).
The only thing sent anywhere is one request to GitHub for the latest release's version number.
No habit data, no settings, nothing about you.
"""

from __future__ import annotations

import json
import re
import ssl
import urllib.request

REPO = "msanjran/habitman"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"   # skips pre-releases

# 1.2.0 · v1.2.0 · 1.0.0-beta.3 · 1.0.0b3 (how Python writes betas)
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-.]?(?:beta|b)\.?(\d+))?$", re.IGNORECASE)
_FINAL = 10**9   # a final release sorts after all of its betas


def parse_version(text: str | None) -> tuple[int, int, int, int] | None:
    """'v1.0.0-beta.2' → (1, 0, 0, 2); '1.2.0' → (1, 2, 0, 10**9). None if it isn't a version."""
    match = _VERSION.match((text or "").strip())
    if not match:
        return None
    major, minor, patch, beta = match.groups()
    return int(major), int(minor), int(patch), int(beta) if beta else _FINAL


def is_newer(latest: str | None, current: str | None) -> bool:
    new, old = parse_version(latest), parse_version(current)
    return new is not None and old is not None and new > old


def same_version(a: str | None, b: str | None) -> bool:
    """'v1.0.0-beta.1' and '1.0.0b1' are the same version."""
    pa = parse_version(a)
    return pa is not None and pa == parse_version(b)


def _ssl_context() -> ssl.SSLContext:
    # The desktop app's bundled Python may not see the system's certificates; certifi
    # (installed with ollama/httpx) carries its own.
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def latest_release(timeout: float = 5) -> str | None:
    """The newest release's tag (e.g. 'v1.3.0'), or None if offline / GitHub didn't answer."""
    request = urllib.request.Request(
        LATEST_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "habitman"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as response:
            tag = json.load(response).get("tag_name")
    except (OSError, ValueError, AttributeError):   # offline, timeout, no releases yet, odd reply
        return None
    return tag if isinstance(tag, str) else None