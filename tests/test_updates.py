import io
import json

import pytest

from pdf_masker import __version__, updates


@pytest.mark.parametrize("a,b,newer", [("1.15.0", "1.14.1", True), ("v1.14.1", "1.14.1", False),
                                       ("1.14.0", "1.14.1", False), ("2.0", "1.99.9", True)])
def test_is_newer(a, b, newer):
    assert updates.is_newer(a, b) is newer


def fake_urlopen(payload):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(request, timeout=0):
        assert request.full_url == updates.API_URL
        assert request.get_header("User-agent").startswith("PDF-Masker/")
        return Response(json.dumps(payload).encode())

    return opener


def test_check_new(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        fake_urlopen({"tag_name": "v99.0.0", "html_url": "https://example.invalid/r"}))
    status, release, _ = updates.check()
    assert status == "new" and release.version == "99.0.0" and release.url == "https://example.invalid/r"


def test_check_latest(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen", fake_urlopen({"tag_name": f"v{__version__}"}))
    assert updates.check()[0] == "latest"


def test_check_offline(monkeypatch):
    def offline(*a, **k):
        raise OSError("네트워크에 연결할 수 없음")

    monkeypatch.setattr(updates.urllib.request, "urlopen", offline)
    status, release, reason = updates.check()
    assert status == "error" and release is None and "네트워크" in reason
