# SPDX-License-Identifier: AGPL-3.0-or-later
"""엑셀 메뉴의 저장·백업·복구: 원본을 잃는 일이 없어야 한다."""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import pytest

from worknote import excelfiles
from worknote.excelfiles import Desk, ExcelError
from worknote.server import make_server
from worknote.store import Store


def backups(desk):
    return [p.read_bytes() for p in desk._list("backup")]


def test_saves_over_with_a_backup(tmp_path):
    desk, file = Desk(tmp_path / "excel"), tmp_path / "명단.xlsx"
    file.write_bytes(b"one")
    data, at, name = desk.read(str(file))
    assert (data, name) == (b"one", "명단.xlsx")
    r = desk.save(str(file), b"two", at)
    assert file.read_bytes() == b"two" and backups(desk) == [b"one"]
    assert desk.save(str(file), b"three", r["mtime"])["name"] == "명단.xlsx" and backups(desk) == [b"one"]      # 백업은 켤 때마다 한 번
    os.utime(file, (1, 1))                              # 다른 곳에서 고쳤다
    assert desk.save(str(file), b"mine", r["mtime"]) == {"changed": True} and file.read_bytes() == b"three"
    assert "path" in desk.save(str(file), b"mine", r["mtime"], force=True) and file.read_bytes() == b"mine"
    assert not list(tmp_path.glob(".worknote-*")) and [x["name"] for x in desk.recents()] == ["명단.xlsx"]


def test_a_failed_save_leaves_the_original(tmp_path, monkeypatch):
    desk, file = Desk(tmp_path / "excel"), tmp_path / "a.xlsx"
    file.write_bytes(b"one")

    def busy(*_):
        raise PermissionError(13, "사용 중")
    monkeypatch.setattr(excelfiles.os, "replace", busy)
    with pytest.raises(ExcelError, match="열려 있거나"):
        desk.save(str(file), b"two")
    assert file.read_bytes() == b"one" and not list(tmp_path.glob(".worknote-*"))
    monkeypatch.undo()
    monkeypatch.setattr(excelfiles.shutil, "copyfile", busy)       # 백업을 남기지 못하면 덮어쓰지 않는다
    with pytest.raises(ExcelError):
        Desk(tmp_path / "excel").save(str(file), b"two")
    assert file.read_bytes() == b"one"


def test_refuses_other_files(tmp_path):
    desk = Desk(tmp_path / "excel")
    for path in ("", "a.xlsx", str(tmp_path / "a.exe"), str(tmp_path / "a.xlsm"), str(tmp_path / "없는 폴더" / "a.xlsx")):
        with pytest.raises(ExcelError):
            desk.save(path, b"x")
    with pytest.raises(ExcelError, match="비어"):
        desk.save(str(tmp_path / "a.xlsx"), b"")
    with pytest.raises(ExcelError, match="찾을 수 없"):
        desk.read(str(tmp_path / "없음.xlsx"))
    for name in ("../a", "", "A b", "a/b"):
        with pytest.raises(ExcelError):
            desk.drop(name)


def test_recovery_and_quiet(tmp_path):
    desk = Desk(tmp_path / "excel")
    desk.keep("a-1", "명단.xlsx", b"work", "창1")
    assert desk.recovery({"창1"}) == []                 # 다른 창에서 하고 있는 작업
    assert [(x["id"], x["name"]) for x in Desk(tmp_path / "excel").recovery(set())] == [("a-1", "명단.xlsx")] and desk.kept("a-1") == b"work"
    file = tmp_path / "b.xlsx"
    file.write_bytes(b"one")
    desk.save(str(file), b"two")
    assert desk.traces() == {"backup": 1, "bytes": 3, "recovery": 1, "recent": 1}
    assert desk.old_copies(str(file), False) == 1 and desk.old_copies(str(file), True) == 1 and not backups(desk)
    assert desk.settings({"quiet": True, "keepDays": 5})["keepDays"] == 0
    desk.keep("a-2", "x", b"work", "")
    assert not desk._list("recovery")
    desk.backed.clear()
    desk.save(str(file), b"three")
    assert not backups(desk)
    desk.purge()
    assert desk.traces() == {"backup": 0, "bytes": 0, "recovery": 0, "recent": 0} and file.read_bytes() == b"three"


def test_old_backups_go(tmp_path):
    desk = Desk(tmp_path / "excel")
    folder = Path(desk.backup_folder())
    for i in range(45):
        (folder / f"2020010{i // 10}-0000{i % 60:02d}_ab12_a.xlsx").write_bytes(b"x")
    mine = folder / "내가 둔 파일.txt"
    mine.write_bytes(b"x")
    desk._trim()
    assert len(desk._list("backup")) == excelfiles.KEEP + 1
    desk.settings({"keepDays": 7})
    assert desk._list("backup") == [mine]               # 우리가 만든 이름이 아니면 건드리지 않는다


def test_api(tmp_path):
    server, api = make_server(Store(tmp_path / "t.db"), token="test-token-not-a-secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base, file = f"http://127.0.0.1:{server.server_address[1]}", tmp_path / "가 +&%.xlsx"
    file.write_bytes(bytes(range(256)))

    def call(path, data=None, window="창"):
        request = urllib.request.Request(base + path, data=data, headers={"X-Token": api.token} | ({"X-Window": "w1"} if window else {}))
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    try:
        status, data, headers = call("/excel-file?" + urlencode({"path": str(file), "t": api.token}))
        assert status == 200 and data == bytes(range(256))
        assert call("/excel-file?" + urlencode({"path": str(file)}))[0] == 403
        assert call("/excel-file?" + urlencode({"path": "/etc/passwd", "t": api.token}))[0] == 400
        body = json.loads(call("/api/excel_save?" + urlencode({"path": str(file), "mtime": headers["X-Mtime"], "force": 0}), b"\x00new")[1])
        assert body["name"] == file.name and file.read_bytes() == b"\x00new" and (tmp_path / "excel" / "backup").is_dir()
        assert call("/api/excel_keep?" + urlencode({"id": "k1", "name": "가.xlsx"}), b"kept")[0] == 200
        assert json.loads(call("/api/excel_recovery", b"{}")[1]) == {"list": []}
        api.windows["w1"] = time.monotonic() - 1000                # 그 창이 갑자기 사라졌다
        assert json.loads(call("/api/excel_recovery", b"{}", window="")[1])["list"][0]["id"] == "k1"
        assert call("/excel-file?" + urlencode({"kept": "k1", "t": api.token}))[1] == b"kept"
        r = json.loads(call("/api/excel_exists", json.dumps({"folder": str(tmp_path), "name": "../가 +&%.xlsx"}).encode())[1])
        assert os.path.dirname(r["path"]) == str(tmp_path)
    finally:
        server.shutdown()
        server.server_close()
