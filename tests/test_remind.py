# SPDX-License-Identifier: AGPL-3.0-or-later
"""기한 알림."""

import os
import subprocess
import sys
from datetime import date

import pytest

from worknote import remind
from worknote.server import Api, ApiError
from worknote.store import Store

TUE, FRI = date(2026, 12, 22), date(2026, 12, 25)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path))
    store = Store(tmp_path / "worknote.db")
    yield store
    store.close()


def test_what_is_due(home):
    for task, due, done in (("지난 일", "2026-12-20", 0), ("오늘 일", "2026-12-22", 0), ("둘째\n오늘 일", "2026-12-22", 0), ("내일 일", "2026-12-23", 0), ("모레 일", "2026-12-24", 0),
                            ("끝낸 일", "2026-12-22", 1), ("글 기한", "다음 주", 0), ("기한 없음", "", 0), (" ", "2026-12-22", 0)):
        home.add("actions", meeting_id=0, task=task, due=due, done=done)
    found = remind.pending(home.path, TUE)
    assert found == {"late": ["지난 일"], "today": ["오늘 일", "둘째 오늘 일"], "soon": ["내일 일"]}
    assert remind.message(found, TUE) == ("할 일: 오늘까지 2건, 기한 지남 1건, 내일까지 1건", "오늘까지: 오늘 일 외 1건\n기한 지남: 지난 일\n내일까지: 내일 일")
    assert remind.message({"late": [], "today": [], "soon": []}, TUE) is None
    title, text = remind.message({"late": ["가" * 300], "today": ["나" * 300], "soon": ["다" * 300]}, TUE)
    assert len(title) < 64 and len(text) < 256


def test_friday_looks_at_monday(home):
    home.add("actions", meeting_id=0, task="월요일 일", due="2026-12-28")
    assert remind.pending(home.path, TUE)["soon"] == [] and remind.pending(home.path, FRI)["soon"] == ["월요일 일"]
    assert "월요일까지 1건" in remind.message(remind.pending(home.path, FRI), FRI)[0]


def test_once_a_day_and_never_writes(home, tmp_path, monkeypatch):
    said, opened = [], []
    monkeypatch.setattr(remind, "open_app", lambda: opened.append(1))
    show = lambda *text: said.append(text) or "click"
    assert remind.run(show, TUE) == 0 and not list(tmp_path.glob("reminded-*"))          # 알릴 것이 없으면 알린 날로 치지 않는다
    home.add("actions", meeting_id=0, task="오늘 일", due="2026-12-22")
    before = (tmp_path / "worknote.db").read_bytes()
    assert remind.run(show, TUE) == 1 and remind.run(show, TUE) == 0 and len(said) == len(opened) == 1
    assert remind.run(show, date(2026, 12, 23)) == 1
    assert (tmp_path / "worknote.db").read_bytes() == before
    assert [f.name for f in tmp_path.glob("reminded-*")] == ["reminded-2026-12-23"]
    (tmp_path / "worknote.db").write_bytes(b"broken" * 1000)
    assert remind.run(show, date(2026, 12, 24)) == 0


def test_failed_notice_is_tried_again(home, tmp_path):
    home.add("actions", meeting_id=0, task="오늘 일", due="2026-12-22")
    assert remind.run(lambda *text: "fail", TUE) == 0 and remind.run(lambda *text: "gone", TUE) == 1


def test_data_on_a_server_share():
    from pathlib import PureWindowsPath

    assert remind._uri(PureWindowsPath(r"\\server\users$\김\worknote.db")).startswith("file:////server/users%24/")
    assert remind._uri(PureWindowsPath(r"C:\Users\a b\worknote.db")) == "file:///C:/Users/a%20b/worknote.db?mode=ro"


def test_two_at_the_same_moment(home):
    """켤 때와 정한 시각의 것이 한꺼번에 불려도 알림은 하나."""
    import threading

    home.add("actions", meeting_id=0, task="오늘 일", due="2026-12-22")
    said, start = [], threading.Barrier(6)

    def go():
        start.wait()
        remind.run(lambda *text: said.append(text) or "gone", TUE)

    threads = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(said) == 1


def test_turning_on_and_off(home, monkeypatch):
    api, calls = Api(home, "t"), []
    with pytest.raises(ApiError):
        api.do_remind({"at": "09:00"})                          # exe 가 아니면 켤 수 없다
    result = {"logon": True, "daily": False}
    monkeypatch.setattr(remind.Reminder, "ready", lambda self: True)
    monkeypatch.setattr(remind, "_exe", lambda: "C:/앱/WorkNote.exe")
    monkeypatch.setattr(remind, "register", lambda exe, at: calls.append((exe, at)) or result)
    monkeypatch.setattr(remind, "unregister", lambda: calls.append("off"))
    for bad in ("9시", "25:00", "9:00", "09:00\n"):
        with pytest.raises(ApiError):
            api.do_remind({"at": bad})
    assert api.do_remind({"at": "08:50"}) == result and home.get_setting("remind") == "08:50"
    api.reminder.refresh("08:50")
    assert calls == [("C:/앱/WorkNote.exe", "08:50")]               # 그대로면 다시 등록하지 않는다
    monkeypatch.setattr(remind, "_exe", lambda: "D:/옮긴 곳/WorkNote.exe")
    api.reminder.refresh("08:50")
    assert calls[-1] == ("D:/옮긴 곳/WorkNote.exe", "08:50")
    api.do_remind({"at": ""})
    assert calls[-1] == "off" and home.get_setting("remind") == ""
    count = len(calls)
    api.reminder.refresh("")
    assert len(calls) == count
    result = {"logon": False, "daily": False}
    monkeypatch.setattr(remind, "register", lambda exe, at: result)
    with pytest.raises(ApiError):
        api.do_remind({"at": "08:50"})
    assert home.get_setting("remind") == ""


def test_merge_from_a_version_without_repeat(home):
    row = home.get("actions", home.add("actions", meeting_id=0, task="정산", due="2026-12-25", repeat="month:1:25"))
    old = {k: v for k, v in row.items() if k != "repeat"} | {"task": "정산하기", "updated": "2999-01-01 00:00:00"}
    home.merge_data({"app": "worknote", "v": 1, "exported": "2999-01-01 00:00:00", "tables": {"actions": [old]}, "inks": {}, "gone": []})
    assert [(a["task"], a["repeat"]) for a in home.all("actions")] == [("정산하기", "month:1:25")]


@pytest.mark.skipif(sys.platform != "win32", reason="윈도우")
def test_windows_registers_and_shows():
    import winreg

    name = f"WorkNote 시험 {os.getpid()}"
    here = lambda: subprocess.run(["schtasks", "/Query", "/TN", name, "/XML"], capture_output=True)
    try:
        assert remind.register(r"C:\새 폴더 & 앱\WorkNote.exe", "08:50", name) == {"logon": True, "daily": True}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, remind.RUN_KEY) as key:
            assert winreg.QueryValueEx(key, name)[0] == '"C:\\새 폴더 & 앱\\WorkNote.exe" --remind'
        assert here().returncode == 0 and b"T08:50:00" in here().stdout.replace(b"\0", b"")
        assert remind.register(r"C:\WorkNote.exe", "17:00", name)["daily"] and b"T17:00:00" in here().stdout.replace(b"\0", b"")
    finally:
        remind.unregister(name)
    assert here().returncode != 0
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, remind.RUN_KEY) as key, pytest.raises(OSError):
        winreg.QueryValueEx(key, name)
    assert remind.notify("할 일: 오늘까지 1건", "오늘까지: 시험", 2) == "gone"
