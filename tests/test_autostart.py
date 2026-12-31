# SPDX-License-Identifier: AGPL-3.0-or-later
"""윈도우 시작 시 자동 실행: 켜고 끄기, 작업 관리자에서 끈 것, 이미 켜져 있을 때."""

import os
import sys

import pytest

from worknote import app, autostart
from worknote.server import Api, ApiError
from worknote.store import Store


class Fake:
    def __init__(self, stuck=False):
        self.on, self.stuck = False, stuck

    def ready(self):
        return True

    def is_on(self):
        return self.on

    def turn(self, on):
        if not self.stuck:
            self.on = on
        return self.on


def test_turning_on_and_off(tmp_path):
    api = Api(Store(tmp_path / "t.db"), "t")
    assert api.do_autostart({}) == {"on": False}
    with pytest.raises(ApiError):
        api.do_autostart({"on": True})                          # exe 가 아니면 켤 수 없다
    api.autostart = Fake()
    assert api.do_boot(None)["autostart_ok"] is True
    assert api.do_autostart({"on": True}) == {"on": True} == api.do_autostart({})
    assert api.do_autostart({"on": False}) == {"on": False} == api.do_autostart({})
    api.autostart = Fake(stuck=True)
    with pytest.raises(ApiError, match="보안 정책"):
        api.do_autostart({"on": True})


def test_no_second_window_at_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path))
    opened = []
    monkeypatch.setattr(app, "open_window", opened.append)
    monkeypatch.setattr(app, "_running_instance", lambda: "http://127.0.0.1:1/?t=x")
    monkeypatch.setattr(app, "show_hidden", lambda address: False)
    lock = app.acquire_lock(tmp_path)
    try:
        monkeypatch.setattr(sys, "argv", ["WorkNote.exe", autostart.FLAG])
        assert app.run() == 0 and opened == []
        monkeypatch.setattr(sys, "argv", ["WorkNote.exe"])
        assert app.run() == 0 and len(opened) == 1
    finally:
        lock.close()


@pytest.mark.skipif(sys.platform != "win32", reason="윈도우")
def test_windows_registry(tmp_path, monkeypatch):
    import winreg

    name = f"WorkNote 시험 {os.getpid()}"
    exe = tmp_path / "새 폴더" / "WorkNote.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setattr(autostart, "_exe", lambda: exe)
    try:
        assert not autostart.is_on(name)
        autostart.refresh(name)
        assert not autostart.is_on(name)                        # 켜지 않은 것을 켜지 않는다
        assert autostart.turn(True, r"C:\없는 곳\WorkNote.exe", name)
        assert autostart._read(autostart.RUN_KEY, name) == '"C:\\없는 곳\\WorkNote.exe" --startup'
        autostart.refresh(name)                                 # 옮긴 자리로 고친다
        assert autostart._read(autostart.RUN_KEY, name) == f'"{exe}" --startup'
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, autostart.APPROVED, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, b"\x03" + bytes(11))
        assert not autostart.is_on(name)                        # 작업 관리자에서 껐다
        assert autostart.turn(True, name=name)
    finally:
        assert autostart.turn(False, name=name) is False
    assert autostart._read(autostart.RUN_KEY, name) is None and autostart._read(autostart.APPROVED, name) is None
