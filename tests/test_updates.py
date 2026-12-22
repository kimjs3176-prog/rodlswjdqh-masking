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


# ---- 프로그램 안 업데이트: 내려받기·확인·바꿔 넣기 (file:// 주소로 인터넷 없이) ----
import hashlib  # noqa: E402


def make_release(tmp_path, payload: bytes, good_hash: bool = True):
    src = tmp_path / "srv" / updates.EXE_NAME
    src.parent.mkdir()
    src.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest() if good_hash else "0" * 64
    sums = src.with_name(updates.SUMS_NAME)
    sums.write_text(f"{digest}  {updates.EXE_NAME}\n")
    return updates.Release("99.0.0", "", assets={updates.EXE_NAME: src.as_uri(), updates.SUMS_NAME: sums.as_uri()})


def test_download_verifies_hash(tmp_path):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    seen = []
    new = updates.download(make_release(tmp_path, b"new exe" * 1000), app_dir, progress=seen.append)
    assert new.read_bytes() == b"new exe" * 1000 and seen and seen[-1] == 1.0


def test_download_rejects_wrong_hash(tmp_path):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    with pytest.raises(updates.UpdateError, match="체크섬"):
        updates.download(make_release(tmp_path, b"tampered", good_hash=False), app_dir)
    assert list(app_dir.iterdir()) == []          # 거부한 파일은 남기지 않는다


def test_release_without_sums_cannot_self_update(tmp_path):
    release = updates.Release("99.0.0", "", assets={updates.EXE_NAME: "https://example.invalid/x"})
    assert not release.can_self_update
    with pytest.raises(updates.UpdateError):
        updates.download(release, tmp_path)


def test_install_swaps_and_cleans(tmp_path):
    exe = tmp_path / "PDF-Masker (1).exe"           # 내려받으며 이름이 바뀐 경우도
    exe.write_bytes(b"old")
    new = tmp_path / "PDF-Masker.new.exe"
    new.write_bytes(b"new")
    updates.install(new, exe, launch=False)
    assert exe.read_bytes() == b"new" and updates.old_path(exe).read_bytes() == b"old" and not new.exists()
    assert updates.cleanup_old(exe) and not updates.old_path(exe).exists()


def test_install_rolls_back(tmp_path, monkeypatch):
    exe = tmp_path / "PDF-Masker.exe"
    exe.write_bytes(b"old")
    new = tmp_path / "PDF-Masker.new.exe"
    new.write_bytes(b"new")
    real = updates.os.replace

    def flaky(src, dst):
        if str(src).endswith(".new.exe"):
            raise PermissionError("잠김")
        return real(src, dst)

    monkeypatch.setattr(updates.os, "replace", flaky)
    with pytest.raises(updates.UpdateError, match="되돌렸어요"):
        updates.install(new, exe, launch=False)
    assert exe.read_bytes() == b"old"                # 원래대로


def test_relaunch_does_not_inherit_the_old_temp_folder(tmp_path, monkeypatch):
    """새 exe 가 앞 프로그램의 임시 폴더(곧 지워진다)를 물려받으면 켜지지 않거나 화면이 깨진다."""
    import app

    calls = []
    monkeypatch.setattr(updates.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "old")
    exe, new = tmp_path / "PDF-Masker.exe", tmp_path / "PDF-Masker.new.exe"
    exe.write_bytes(b"old")
    new.write_bytes(b"new")
    updates.install(new, exe)
    monkeypatch.setattr(app.sys, "executable", str(exe))
    monkeypatch.setattr(app.sys, "argv", [str(exe)])
    assert app.restart_clean() is False                    # 파이썬으로 실행 중
    monkeypatch.setattr(app.sys, "frozen", True, raising=False)
    assert app.restart_clean() is True                     # 1.17.0 이 켰다
    assert len(calls) == 2
    for args, kw in calls:
        assert args == [str(exe), "--clean"] and kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
        assert not [k for k in kw["env"] if k.startswith("_PYI_")]
    for argv in ([str(exe), "--clean"], [str(exe), "--multiprocessing-fork", "x"], [str(exe), "--open-request", "r.json"]):
        monkeypatch.setattr(app.sys, "argv", argv)
        assert app.restart_clean() is False                # 되풀이하지 않고, 하위 프로세스·파일 열기는 그대로
    updates.cleanup_old(exe)
    monkeypatch.setattr(app.sys, "argv", [str(exe)])
    assert app.restart_clean() is False                    # 평소 실행
