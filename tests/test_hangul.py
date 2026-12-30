# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글 작성 도우미: 다른 프로그램 창의 커서 자리에 글을 넣고, 고른 글을 가져온다. CI 에는 한글이 없어 글 칸 하나짜리 창으로 시험한다."""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from worknote import hangul
from worknote.server import make_server
from worknote.store import Store

windows = pytest.mark.skipif(sys.platform != "win32", reason="윈도우")
EDITOR = r"""
import sys, tkinter as tk
root = tk.Tk(); root.title("시험 문서.hwpx [C:\\문서\\] - 한글"); root.geometry("500x300+60+60")
box = tk.Text(root, undo=False); box.pack(); box.insert("1.0", sys.argv[2]); box.focus_set()
if sys.argv[3] == "all": box.tag_add("sel", "1.0", "end-1c")
def save():
    with open(sys.argv[1], "w", encoding="utf-8") as f: f.write(box.get("1.0", "end-1c"))
    root.after(100, save)
save(); root.after(90000, root.destroy); root.mainloop()
"""


def test_document_name():
    assert hangul.doc_name("2027 포럼 개최 계획(안)v2 .hwpx [C:\\Users\\user\\Downloads\\] - 한글") == "2027 포럼 개최 계획(안)v2 .hwpx"
    assert hangul.doc_name("빈 문서 1 - 한글") == "빈 문서 1"
    assert hangul.doc_name("2026-예산 [검토].hwp [D:\\] - 한글 2022") == "2026-예산 [검토].hwp"
    assert hangul.doc_name("한글") == "한글"
    assert hangul.doc_name("계획.hwpx* [D:\\] - 한글") == hangul.doc_name("계획.hwpx [D:\\] - 한글") == "계획.hwpx"      # 고치는 중에도 같은 문서
    assert hangul.same_text("가\r\n나", "가\n나") and not hangul.same_text("가", "나")


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우가 아닌 곳")
def test_only_on_windows():
    assert hangul.where() == "" and not hangul.ready()
    for run in (lambda: hangul.paste("가"), hangul.take):
        with pytest.raises(hangul.HangulError, match="Windows"):
            run()


def test_api(tmp_path):
    server, api = make_server(Store(tmp_path / "t.db"), token="test-token-not-a-secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class Fake:
        def __init__(self):
            self.got = []

        def ready(self):
            return True

        def where(self):
            return "계획.hwpx"

        def paste(self, text):
            self.got.append(text)
            return "계획.hwpx"

        def take(self):
            raise hangul.HangulError("한글에서 고른 글이 없습니다.")

    def call(name, body=None):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/{name}", data=json.dumps(body or {}).encode(), headers={"X-Token": api.token})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    api.hangul = Fake()
    try:
        assert call("boot")[1]["hangul_ok"] is True
        assert call("hangul_where") == (200, {"name": "계획.hwpx"})
        assert call("hangul_paste", {"text": "가\n나"}) == (200, {"name": "계획.hwpx"}) and api.hangul.got == ["가\n나"]
        assert call("hangul_paste", {"text": ""})[0] == 400 and call("hangul_paste", {"text": 3})[0] == 400 and len(api.hangul.got) == 1
        assert call("hangul_take") == (400, {"error": "한글에서 고른 글이 없습니다."})
    finally:
        server.shutdown()
        server.server_close()


def wait(ok, seconds=20):
    end = time.time() + seconds
    while time.time() < end and not ok():
        time.sleep(0.1)
    return ok()


@pytest.fixture
def editor(tmp_path):
    """글 칸 하나짜리 창. 파이썬 이름을 바꾼 사본은 쓸 수 없으므로 실제 실행 파일 이름으로 찾는다."""
    running = []

    def start(text="", select=""):
        script, out = tmp_path / "editor.py", tmp_path / f"out{len(running)}.txt"
        script.write_text(EDITOR, encoding="utf-8")
        running.append(subprocess.Popen([getattr(sys, "_base_executable", sys.executable), str(script), str(out), text, select]))
        programs = {os.path.basename(getattr(sys, "_base_executable", sys.executable)).lower()}
        assert wait(lambda: out.exists() and hangul.where(programs) == "시험 문서.hwpx"), running[-1].poll()
        return programs, lambda: out.read_text(encoding="utf-8")

    yield start
    for p in running:
        p.kill()
        p.wait()


def copy(text):
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{text}'"], check=True, timeout=60)


@windows
def test_pastes_at_the_cursor_of_another_window(editor):
    programs, text = editor("앞글 ")
    copy("일시: 2026. 1. 5.(월)")
    with pytest.raises(hangul.HangulError, match="바뀌어"):
        hangul.paste("다른 글", programs)
    assert text() == "앞글 "
    assert hangul.paste("일시: 2026. 1. 5.(월)", programs) == "시험 문서.hwpx"
    assert wait(lambda: "일시: 2026. 1. 5.(월)" in text()), text()
    assert len(text()) == len("앞글 일시: 2026. 1. 5.(월)")


@windows
def test_takes_and_replaces_the_selected_text(editor):
    copy("전에 복사한 글")
    programs, text = editor("금번 회의", "all")
    assert hangul.take(programs) == "금번 회의"
    copy("이번 회의")
    hangul.paste("이번 회의", programs)
    assert wait(lambda: text() == "이번 회의"), text()


@windows
def test_says_when_nothing_is_open_or_selected(editor):
    with pytest.raises(hangul.HangulError, match="열려 있는 한글 문서가 없습니다"):
        hangul.paste("가", {"no-such-program.exe"})
    copy("그대로")
    programs, _ = editor("고르지 않은 글")
    with pytest.raises(hangul.HangulError, match="고른 글이 없습니다"):
        hangul.take(programs)
