# SPDX-License-Identifier: AGPL-3.0-or-later
"""찾은 파일을 다른 폴더로 옮기기."""

import errno
import os
import struct
import subprocess
import sys

import pytest

from worknote import filesearch, moving
from worknote.server import Api, ApiError
from worknote.store import Store


@pytest.fixture
def two(tmp_path):
    a, b = tmp_path / "가", tmp_path / "나"
    a.mkdir(), b.mkdir()
    (a / "보고서.txt").write_text("새것", "utf-8")
    return a, b


def test_move_never_overwrites(two):
    a, b = two
    (b / "보고서.txt").write_text("있던 것", "utf-8")
    with pytest.raises(moving.NameTaken):
        moving.move_file(str(a / "보고서.txt"), str(b))
    assert (a / "보고서.txt").exists()
    new = moving.move_file(str(a / "보고서.txt"), str(b), number=True)
    assert new == str(b / "보고서 (2).txt") and not (a / "보고서.txt").exists()
    assert (b / "보고서.txt").read_text("utf-8") == "있던 것" and (b / "보고서 (2).txt").read_text("utf-8") == "새것"
    for folder in (b, b / "없음"):
        with pytest.raises(OSError):
            moving.move_file(new, str(folder))
    assert os.path.exists(new)


def test_move_to_another_drive(two, monkeypatch):
    a, b = two
    src, real = str(a / "보고서.txt"), os.rename

    def rename(old, new):
        if old == src:
            raise OSError(errno.EXDEV, "다른 드라이브")
        real(old, new)

    monkeypatch.setattr(moving.os, "rename", rename)
    keep = os.remove

    def locked(path):
        if path == src:
            raise PermissionError(errno.EACCES, "열려 있음")
        keep(path)

    monkeypatch.setattr(moving.os, "remove", locked)            # 원래 파일을 지우지 못하면 사본도 남기지 않는다
    with pytest.raises(OSError, match="열려 있거나"):
        moving.move_file(src, str(b))
    assert os.path.exists(src) and os.listdir(b) == []
    monkeypatch.setattr(moving.os, "remove", keep)
    assert moving.move_file(src, str(b)) == str(b / "보고서.txt")
    assert not os.path.exists(src) and os.listdir(b) == ["보고서.txt"]


def test_index_follows_the_move_and_back(two, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    a, b = two
    store = Store(tmp_path / "home" / "w.db")
    api = Api(store, "t")
    find = lambda: [h["path"] for h in api.index.find("보고서")["hits"]]
    try:
        api.index.ensure([str(tmp_path)])
        api.index.wait()
        old = str(a / "보고서.txt")
        new = api.do_move({"path": old, "folder": str(b)})["path"]
        assert find() == [new]
        assert api.do_move({"path": new, "folder": str(a)})["path"] == old and find() == [old]
        assert api.do_move({"path": old, "folder": str(b)})["path"] == new and find() == [new]
        (a / "보고서.txt").write_text("x")
        assert api.do_move({"path": new, "folder": str(a)}) == {"taken": True} and os.path.exists(new)
        for bad in (str(a), str(store.path), str(a / "없음.txt")):
            with pytest.raises(ApiError):
                api.do_move({"path": bad, "folder": str(b)})
        cut = []
        api.cutter = lambda paths, copied: cut.append((paths, copied))
        api.do_cut({"path": new})
        assert cut == [([new], False)] and api.do_gone({"paths": [new]}) == {"gone": []}
        os.remove(new)                                          # 탐색기에 붙여 넣은 것과 같다
        assert api.do_gone({"paths": [new]}) == {"gone": [new]} and new not in find()
    finally:
        store.close()


def test_clipboard_bytes():
    data = moving.drop_files(["C:\\가\\a.txt"])
    assert struct.unpack("<IiiII", data[:20]) == (20, 0, 0, 0, 1) and data[20:].decode("utf-16-le") == "C:\\가\\a.txt\0\0"


def test_which_folder_the_window_shows():
    opened = {"desktop": "C:\\Users\\a\\Desktop", "folders": [{"hwnd": 7, "path": "C:\\가"}, {"hwnd": 7, "path": "C:\\나"}, {"hwnd": 9, "path": "D:\\"}]}
    look = lambda *w: moving.folders_under(w, opened)
    assert look(9, "CabinetWClass", "D:") == ["D:\\"] and look(0, "", "") == [] and look(5, "Chrome_WidgetWin_1", "가") == []
    assert look(1, "Progman", "") == [opened["desktop"]]
    if sys.platform == "win32":
        assert look(7, "CabinetWClass", "나 - 파일 탐색기") == ["C:\\나", "C:\\가"]        # 보고 있는 탭이 앞


@pytest.mark.skipif(sys.platform != "win32", reason="윈도우 탐색기")
def test_finds_the_open_explorer_window(two):
    import ctypes
    import time
    os.startfile(str(two[1]))
    end, mine = time.time() + 40, []
    while time.time() < end and not mine:
        mine = [f for f in moving.open_folders()["folders"] if os.path.normcase(f["path"]) == os.path.normcase(os.path.realpath(two[1])) or f["path"].endswith("\\나")]
        time.sleep(0.5)
    assert mine, moving.open_folders()
    user, hwnd = ctypes.WinDLL("user32"), mine[0]["hwnd"]
    user.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_uint]
    user.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    try:
        user.SetWindowPos(hwnd, -1, 50, 50, 700, 500, 0x40)          # 맨 위에 두고 그 위에 마우스를 놓는다
        time.sleep(1)
        user.SetCursorPos(400, 300)
        window = moving.window_at_cursor()
        assert window[0] == hwnd and window[1] in moving.EXPLORER, window
        assert moving.folders_under(window, moving.open_folders()) == [mine[0]["path"]]
    finally:
        user.PostMessageW(hwnd, 0x0010, None, None)                  # 연 창을 닫는다


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 된다")
def test_cut_needs_windows(two):
    with pytest.raises(OSError):
        moving.cut([str(two[0] / "보고서.txt")])


@pytest.mark.skipif(sys.platform != "win32", reason="윈도우 클립보드와 탐색기")
def test_cut_then_paste_in_explorer_moves(two):
    """탐색기가 쓰는 그 '붙여넣기'로 폴더에 붙이면 파일이 옮겨진다."""
    a, b = two
    moving.cut([str(a / "보고서.txt")])
    script = ("Add-Type -AssemblyName System.Windows.Forms; $d=[Windows.Forms.Clipboard]::GetDataObject();"
              "$m=$d.GetData('Preferred DropEffect'); if($m.ReadByte() -ne 2){exit 3}; if($d.GetFileDropList().Count -ne 1){exit 4};"
              "(New-Object -ComObject Shell.Application).NameSpace($env:TO).Self.InvokeVerb('Paste');"
              "foreach($i in 1..100){ if(Test-Path -LiteralPath $env:WANT){exit 0}; [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 100 }; exit 5")
    done = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], env={**os.environ, "TO": str(b), "WANT": str(b / "보고서.txt")}, capture_output=True, timeout=90)
    assert done.returncode == 0, (done.returncode, done.stdout[-800:], done.stderr[-800:])
    assert (b / "보고서.txt").read_text("utf-8") == "새것" and not (a / "보고서.txt").exists()


def test_rename_keeps_other_files_and_checks_the_name(two, tmp_path, monkeypatch):
    a, _ = two
    path = str(a / "보고서.txt")
    (a / "있음.txt").write_text("있던 것", "utf-8")
    with pytest.raises(moving.NameTaken):
        moving.rename_file(path, "있음.txt")
    for bad in ("", " ", "..", "가/나.txt", "가\\나.txt", 'a"b.txt', "con.txt", "NUL", "끝점.", "a:b", "가\n.txt"):
        with pytest.raises(OSError):
            moving.rename_file(path, bad)
    assert (a / "있음.txt").read_text("utf-8") == "있던 것" and os.path.exists(path)
    new = moving.rename_file(path, " 새 보고서.TXT ")
    assert new == str(a / "새 보고서.TXT") and moving.rename_file(new, "새 보고서.txt") == str(a / "새 보고서.txt")       # 큰 글자·작은 글자만 바꾸기
    assert sorted(os.listdir(a)) == ["새 보고서.txt", "있음.txt"]

    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    store = Store(tmp_path / "home" / "w.db")
    api = Api(store, "t")
    try:
        api.index.ensure([str(tmp_path)])
        api.index.wait()
        now = api.do_rename({"path": str(a / "새 보고서.txt"), "name": "계약서.txt"})["path"]
        found = lambda q: [h["name"] for h in api.index.find(q)["hits"]]
        assert found("계약서") == ["계약서.txt"] and found("보고서") == []
        assert api.do_rename({"path": now, "name": "있음.txt"}) == {"taken": True}
        with pytest.raises(ApiError):
            api.do_rename({"path": str(store.path), "name": "x.db"})
        api.do_rename({"path": now, "name": "새 보고서.txt"})
        assert found("보고서") == ["새 보고서.txt"] and found("계약서") == []
        dragged = []
        api.dragger = lambda paths: dragged.append(paths) or "drop"
        assert api.do_drag({"paths": [str(a / "있음.txt")]}) == {"state": "drop"} and dragged == [[str(a / "있음.txt")]]
        with pytest.raises(ApiError):
            api.do_drag({"paths": [str(store.path)]})
    finally:
        store.close()


def test_answers_do_not_wait_for_the_network(tmp_path, monkeypatch):
    """머리와 본문을 나눠 보내면 요청마다 40ms 쯤 헛기다린다. 이어 쓰는 연결에서 그러지 않는지."""
    import http.client
    import threading
    import time

    from worknote.server import make_server

    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path))
    store = Store(tmp_path / "w.db")
    server, _ = make_server(store, token="t")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        link = http.client.HTTPConnection("127.0.0.1", server.server_port)
        times = []
        for _ in range(20):
            start = time.perf_counter()
            link.request("GET", "/app.css")
            assert link.getresponse().read()
            times.append(time.perf_counter() - start)
        assert sorted(times)[10] < 0.03, times
        assert server.RequestHandlerClass.disable_nagle_algorithm
    finally:
        server.shutdown()
        store.close()
