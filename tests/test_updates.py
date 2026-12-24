import io
import json

import pytest

from habitman import updates


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1.2.0", (1, 2, 0, 10**9)),
        ("v1.2.0", (1, 2, 0, 10**9)),
        ("1.0.0-beta.3", (1, 0, 0, 3)),
        ("v1.0.0-beta.3", (1, 0, 0, 3)),
        ("1.0.0b3", (1, 0, 0, 3)),
        (" v2.10.1 ", (2, 10, 1, 10**9)),
    ],
)
def test_parse_version(text, expected):
    assert updates.parse_version(text) == expected


@pytest.mark.parametrize("text", ["", None, "dev", "1.2", "v1.2.x", "latest"])
def test_parse_version_rejects(text):
    assert updates.parse_version(text) is None


@pytest.mark.parametrize(
    "latest, current, newer",
    [
        ("v1.3.0", "1.2.0", True),
        ("v1.2.0", "1.2.0", False),
        ("v1.1.9", "1.2.0", False),
        ("v1.10.0", "1.9.0", True),            # numbers, not text
        ("v1.0.0", "1.0.0b3", True),           # final beats its betas
        ("v1.0.0-beta.4", "1.0.0b3", True),
        ("v1.0.0-beta.2", "1.0.0b3", False),
        ("v1.3.0", "dev", False),              # running from source: never nag
        (None, "1.2.0", False),                # offline
    ],
)
def test_is_newer(latest, current, newer):
    assert updates.is_newer(latest, current) is newer


def test_same_version():
    assert updates.same_version("v1.0.0-beta.1", "1.0.0b1")
    assert updates.same_version("v1.2.0", "1.2.0")
    assert not updates.same_version("v1.2.1", "1.2.0")
    assert not updates.same_version("dev", "dev")


def test_latest_release_reads_tag(monkeypatch):
    def fake_urlopen(request, timeout, context):
        assert request.full_url == updates.LATEST_API
        return io.BytesIO(json.dumps({"tag_name": "v1.4.0", "assets": []}).encode())

    monkeypatch.setattr(updates.urllib.request, "urlopen", fake_urlopen)
    assert updates.latest_release() == "v1.4.0"


def test_latest_release_offline_is_none(monkeypatch):
    def offline(*args, **kwargs):
        raise OSError("no network")

    monkeypatch.setattr(updates.urllib.request, "urlopen", offline)
    assert updates.latest_release() is None