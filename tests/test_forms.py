"""서식 보관함 시험: 목록·미리보기·사본 만들기·모두 저장."""

import io
import json
import re
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree

import pytest

from worknote import forms
from worknote.server import make_server
from worknote.store import Store

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def web(tmp_path):
    store = Store(tmp_path / "t.db")
    store.set_setting("form_folder", str(tmp_path / "사본"))
    server, api = make_server(store, token="test-token-not-a-secret")
    opened = []
    api.opener = opened.append
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(name, body=None):
        request = urllib.request.Request(f"{base}/api/{name}", data=json.dumps(body or {}).encode(), headers={"X-Token": api.token})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def image(file, page=0, token=api.token):
        try:
            with urllib.request.urlopen(f"{base}/form?t={token}&file={quote(file)}&page={page}", timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    call.api, call.opened, call.image, call.store = api, opened, image, store
    yield call
    server.shutdown()
    server.server_close()
    store.close()


# ---------------------------------------------------------------- 넣어 둔 서식


def test_every_form_is_complete():
    items = forms.catalog()
    assert len({f["file"] for f in items}) == len(items) >= 108
    for f in items:
        assert f["group"] and f["desc"] and f["guide"] and f["previews"], f["file"]
        with zipfile.ZipFile(forms.FILES / f["file"]) as z:
            assert z.testzip() is None and z.read("mimetype") == b"application/hwp+zip", f["file"]
        for page in range(len(f["previews"])):
            assert forms.preview(f["file"], page).startswith(b"\x89PNG"), f["file"]
    listed = {f["file"] for f in items} | {p for f in items for p in f["previews"]} | {"forms.json"}
    assert {p.relative_to(forms.FILES).as_posix() for p in forms.FILES.rglob("*") if p.is_file()} == listed      # 남는 파일 없음


def test_license_text_and_notice_for_every_source():
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for f in forms.catalog():
        name = forms.license_name(f)
        if not name:
            law = f["source"]["url"].startswith(forms.LAW_SITE)
            assert f["source"]["license"] == ("저작권법 제7조에 따라 보호받지 않는 저작물" if law else "자체 제작")
            assert not law or ("시행 기준" in f["guide"] and re.search(r"「.+」 별지 제\d+호", f["source"]["name"])), f["file"]
            continue
        text = (ROOT / "licenses" / "forms" / f"{name}.txt").read_text(encoding="utf-8")
        assert ("Apache License" if "Apache" in f["source"]["license"] else "Permission is hereby granted") in text
        assert f"licenses/forms/{name}.txt" in notices


def test_public_forms_hold_no_internal_or_personal_data():
    """공개 저장소에 올라가는 서식이다. 기관 내부 양식이나 실제 연락처가 섞이면 실패한다."""
    bad = re.compile(r"농진원|한국농업기술진흥원|01\d-\d{3,4}-\d{4}|\d{6}-[1-4]\d{6}|[\w.]+@[\w-]+\.\w+")
    for f in forms.catalog():
        assert "내부" not in f["source"]["license"], f["file"]
        with zipfile.ZipFile(forms.FILES / f["file"]) as z:
            text = " ".join(re.sub(r"<[^>]+>", "", z.read(n).decode("utf-8")) for n in z.namelist() if re.search(r"section\d+\.xml|PrvText|content\.hpf", n))
        assert not bad.search(text + f["title"] + f["guide"] + f["name"]), f["file"]


def test_made_forms_match_their_definitions():
    """tools/form_defs.py 를 고치고 make_forms.py 를 돌리지 않았거나, hwpx 를 손으로 고쳤으면 실패한다."""
    tools = str(ROOT / "tools")
    sys.path.insert(0, tools)
    try:
        import make_forms
        from form_defs import FORMS
    finally:
        sys.path.remove(tools)
    assert len(FORMS) == 69
    for f in FORMS:
        listed = forms.find(f["file"])
        assert {k: listed[k] for k in ("title", "guide", "group", "source")} == {k: f[k] for k in ("title", "guide", "group", "source")}
        made = make_forms.build(f["blocks"], f["title"], f.get("landscape", False), f.get("number", False))
        with zipfile.ZipFile(io.BytesIO(made)) as a, zipfile.ZipFile(forms.FILES / f["file"]) as b:
            assert a.namelist() == b.namelist() and a.namelist()[0] == "mimetype", f["file"]
            for name in a.namelist():
                assert a.read(name) == b.read(name), (f["file"], name)
                if name.endswith((".xml", ".hpf", ".rdf")):
                    ElementTree.fromstring(a.read(name))
            header, section = a.read("Contents/header.xml").decode(), a.read("Contents/section0.xml").decode()
        for ref, tag in (("charPrIDRef", "charPr"), ("paraPrIDRef", "paraPr"), ("borderFillIDRef", "borderFill")):      # 없는 모양을 가리키면 한글이 못 연다
            assert set(re.findall(rf'{ref}="(\d+)"', section)) <= set(re.findall(rf'<hh:{tag} id="(\d+)"', header)), (f["file"], ref)


# ---------------------------------------------------------------- 사본 만들기


def test_folder_from_the_old_program_name_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(forms.filesearch, "default_folders", lambda: [str(tmp_path / "Documents")])
    assert Path(forms.default_folder()).name == "서무비서 서식"
    (tmp_path / "Documents" / "업무수첩 서식").mkdir(parents=True)
    assert Path(forms.default_folder()).name == "업무수첩 서식"


def test_copies_are_numbered_and_never_replace(tmp_path):
    file = forms.catalog()[0]["file"]
    first = forms.make_copy(file, tmp_path / "새 폴더")
    first.write_bytes(b"edited by user")
    second = forms.make_copy(file, tmp_path / "새 폴더")
    assert first.name == file and second.name == f"{Path(file).stem} (2).hwpx"
    assert first.read_bytes() == b"edited by user" and second.read_bytes() == (forms.FILES / file).read_bytes()


def test_copy_works_where_links_are_not_supported(tmp_path, monkeypatch):
    def no_link(*_):
        raise PermissionError("no hard links here")

    monkeypatch.setattr(forms.os, "link", no_link)
    file = forms.catalog()[0]["file"]
    assert forms.make_copy(file, tmp_path).read_bytes() == (forms.FILES / file).read_bytes()
    assert forms.make_copy(file, tmp_path).name.endswith("(2).hwpx")
    assert not list(tmp_path.glob(".worknote-*"))


def test_save_all_keeps_existing_and_goes_on_after_failure(tmp_path, monkeypatch):
    names = [f["file"] for f in forms.catalog()[:3]]
    group = forms.safe_name(forms.catalog()[0]["group"])
    kept = tmp_path / group / names[0]
    kept.parent.mkdir()
    kept.write_bytes(b"keep")
    copy = forms._copy_new

    def broken(src, dest):
        if dest.name == names[1]:
            raise OSError("disk full")
        return copy(src, dest)

    monkeypatch.setattr(forms, "_copy_new", broken)
    assert forms.save_all(names, tmp_path) == {"saved": 1, "skipped": 1, "failed": [names[1]]}
    assert kept.read_bytes() == b"keep"


def test_concurrent_file_is_not_replaced_and_partial_copy_is_removed(tmp_path, monkeypatch):
    src, dest = forms.FILES / forms.catalog()[0]["file"], tmp_path / "a.hwpx"
    original = forms.shutil.copyfileobj

    def other_writer(a, b):
        original(a, b)
        dest.write_bytes(b"other")

    monkeypatch.setattr(forms.shutil, "copyfileobj", other_writer)
    assert forms._copy_new(src, dest) is False and dest.read_bytes() == b"other"
    dest.unlink()

    def interrupted(_, b):
        b.write(b"half")
        raise OSError("stop")

    monkeypatch.setattr(forms.shutil, "copyfileobj", interrupted)
    with pytest.raises(OSError):
        forms._copy_new(src, dest)
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- 화면과 주고받기


def test_first_run_has_no_new_forms_then_marks_added_ones(web):
    boot = web("boot")[1]["forms"]
    assert boot["new"] == [] and len(boot["list"]) == len(forms.catalog())
    files = [f["file"] for f in forms.catalog()]
    web("setting", {"key": "seen_forms", "value": json.dumps(files[1:])})
    assert web("boot")[1]["forms"]["new"] == files[:1]
    web("setting", {"key": "seen_forms", "value": "망가진 값"})
    assert web("boot")[1]["forms"]["new"] == []


def test_api_copies_and_opens(web, tmp_path):
    file = forms.catalog()[0]["file"]
    status, r = web("form_copy", {"file": file, "open": True})
    assert status == 200 and r["opened"] and web.opened == [r["path"]] and Path(r["path"]) == tmp_path / "사본" / file
    status, r = web("form_copy", {"file": file})
    assert not r["opened"] and len(web.opened) == 1 and Path(r["path"]).exists()

    def no_program(_):
        raise OSError("no app")

    web.api.opener = no_program
    status, r = web("form_copy", {"file": file, "open": True})
    assert status == 200 and not r["opened"] and Path(r["path"]).exists()


def test_api_save_all_and_errors(web, tmp_path):
    files = [f["file"] for f in forms.catalog()]
    status, r = web("form_save_all", {"files": files, "folder": str(tmp_path)})
    assert status == 200 and r["saved"] == len(files) and r["failed"] == []
    assert web("form_save_all", {"files": files, "folder": str(tmp_path / "없음")})[0] == 400
    assert web("form_copy", {"file": "../forms.json"})[0] == 400
    (tmp_path / "막힘").write_bytes(b"file")
    web.store.set_setting("form_folder", str(tmp_path / "막힘" / "안"))
    status, r = web("form_copy", {"file": files[0]})
    assert status == 400 and "저장 폴더" in r["error"]


def test_preview_image_needs_token_and_known_form(web):
    file = forms.catalog()[0]["file"]
    assert web.image(file)[1].startswith(b"\x89PNG")
    assert web.image(file, token="wrong")[0] == 403
    assert web.image(file, page=99)[0] == 404 and web.image(file, page=-1)[0] == 404 and web.image("../../server.py")[0] == 404
