# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글 자동화: 부탁하는 차례와 값은 흉내 낸 한글로, 연결하는 방법(실행 중인 개체 찾기, 속성·함수 부르기)은 윈도우의 진짜 개체로 시험한다."""

import ctypes
import json
import sys
import threading
import urllib.error
import urllib.request

import pytest

from worknote import hangulcom
from worknote.hangul import HangulError
from worknote.server import make_server
from worknote.store import Store

windows = pytest.mark.skipif(sys.platform != "win32", reason="윈도우")


class Fake:
    """부른 것을 적어 두는 가짜 자동화 개체."""

    def __init__(self, log, name="", fail=()):
        self.log, self.name, self.fail, self.kids = log, name, fail, {}

    def get(self, name):
        return self.kids.setdefault(name, Fake(self.log, name, self.fail))

    def put(self, name, value):
        self.log.append((self.name, name, value))

    def call(self, name, *args):
        self.log.append((name, *[a.name if isinstance(a, Fake) else a for a in args]))
        return False if args and args[0] in self.fail else 7 if name == "FindDir" else True


def test_runs_only_known_actions():
    log = []
    hangulcom.act(Fake(log), "numbers")
    assert log == [("Run", "TableInsertComma"), ("Run", "ParagraphShapeAlignRight")]
    with pytest.raises(HangulError, match="표 안에"):
        hangulcom.act(Fake([], fail=("TableFormulaSumAuto",)), "sum")
    with pytest.raises(HangulError, match="모르는"):
        hangulcom.run("FileClose")
    # 화면의 단추는 모두 실행할 수 있는 이름이어야 한다
    from pathlib import Path
    page = (Path(hangulcom.__file__).parent / "web" / "writepage.js").read_text("utf-8")
    import re
    names = re.findall(r"\['([a-z_]+)', '", page.split("const QUICK")[1].split("const quickUsed")[0])
    assert len(names) > 20 and set(names) == set(hangulcom.ACTIONS)


def test_replace_and_table_steps():
    log = []
    assert hangulcom.replace_in(Fake(log), [["금번", "이번"], ["워크샵", "워크숍"]]) == 2
    assert ("HFindReplace", "FindString", "금번") in log and ("HFindReplace", "ReplaceString", "워크숍") in log and ("HFindReplace", "Direction", 7) in log
    assert log[0] == ("GetDefault", "AllReplace", "HSet") and log.count(("Execute", "AllReplace", "HSet")) == 2
    log = []
    hangulcom.table_in(Fake(log), [["구분", "금액"], ["", "1,200"]], [1], True)
    assert [x for x in log if x[0] == "HTableCreation"][:2] == [("HTableCreation", "Rows", 2), ("HTableCreation", "Cols", 2)]
    assert [x[2] if x[0] == "HInsertText" else x[1] for x in log if x[0] == "HInsertText" or x[0] == "Run"] == [
        "ParagraphShapeAlignCenter", "구분", "TableRightCell", "ParagraphShapeAlignCenter", "금액", "TableRightCell", "ParagraphShapeAlignLeft", "TableRightCell", "ParagraphShapeAlignRight", "1,200"]
    with pytest.raises(HangulError, match="표를 만들지"):
        hangulcom.table_in(Fake([], fail=("TableCreate",)), [["가"]], [], False)


def test_api(tmp_path):
    server, api = make_server(Store(tmp_path / "t.db"), token="test-token-not-a-secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    got = []

    class App:
        def run(self, name):
            raise HangulError("지금 자리에서는 할 수 없습니다.")

        def whole_text(self):
            return "가"

        def replace(self, pairs):
            got.append(pairs)
            return 1

        def table(self, *args):
            got.append(args)

    def call(name, body=None):
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/{name}", data=json.dumps(body or {}).encode(), headers={"X-Token": api.token})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    api.hangul_app = App()
    try:
        assert call("hangul_run", {"name": "sum"}) == (400, {"error": "지금 자리에서는 할 수 없습니다."})
        assert call("hangul_text") == (200, {"text": "가"})
        assert call("hangul_replace", {"pairs": [["금번", "이번"]]}) == (200, {"done": 1})
        for bad in (None, [], [["가"]], [["", "나"]], [["가\n", "나"]], [["^n", "나"]], ["가나"], [[1, 2]]):
            assert call("hangul_replace", {"pairs": bad})[0] == 400, bad
        assert call("hangul_table", {"rows": [["가", "1"]], "right": [1], "head": True})[0] == 200
        for bad in ([], [["가"], ["나", "다"]], [[1]], [["가"] * 30] * 30):
            assert call("hangul_table", {"rows": bad})[0] == 400
        assert got == [[["금번", "이번"]], ([["가", "1"]], [1], True)]
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우가 아닌 곳")
def test_only_on_windows():
    with pytest.raises(HangulError, match="Windows"):
        hangulcom.run("sum")


@pytest.fixture
def shared_book():
    """한글처럼 자기 스레드에서 메시지를 처리하는 개체(Scripting.Dictionary)를 실행 중인 개체 목록에 올린다.
    이 개체는 만든 스레드(STA)에 묶여 있어, 다른 스레드가 만든 대리 개체로는 올릴 수 없다."""
    ready, done, wrong = threading.Event(), threading.Event(), []

    def host():
        from ctypes import wintypes
        ole, _ = hangulcom._libs()
        user = ctypes.WinDLL("user32")
        rot, name, thing, mark, kind, message = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_uint32(), hangulcom._Guid(), wintypes.MSG()
        ole.CoInitializeEx(None, 2)
        try:
            for code in (ole.CLSIDFromProgID(ctypes.c_wchar_p("Scripting.Dictionary"), ctypes.byref(kind)), ole.CoCreateInstance(ctypes.byref(kind), None, 1, ctypes.byref(hangulcom._DISPATCH), ctypes.byref(thing)),
                         ole.CreateItemMoniker(ctypes.c_wchar_p("!"), ctypes.c_wchar_p("TestObject.1"), ctypes.byref(name)), ole.GetRunningObjectTable(0, ctypes.byref(rot))):
                assert code == 0, hex(code & 0xFFFFFFFF)
            code = hangulcom._method(rot, 3, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(rot, 1, thing, name, ctypes.byref(mark))
            assert code >= 0, hex(code & 0xFFFFFFFF)
            ready.set()
            while not done.wait(0.005):
                while user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                    user.DispatchMessageW(ctypes.byref(message))
            hangulcom._method(rot, 4, ctypes.c_uint32)(rot, mark)
        except Exception as e:
            wrong.append(e)
        finally:
            for p in (thing, name, rot):
                hangulcom._release(p)
            ole.CoUninitialize()
            ready.set()

    thread = threading.Thread(target=host, daemon=True)
    thread.start()
    assert ready.wait(20) and not wrong, wrong
    yield
    done.set()
    thread.join(20)
    assert not wrong and not thread.is_alive(), wrong


@windows
def test_talks_to_a_running_object(shared_book):
    """한글을 찾을 때와 같은 길로 개체를 찾아 속성을 읽고 쓰고 함수를 부른다."""
    with hangulcom.running("!NoSuchObject.") as none:
        assert none == []
    for _ in range(3):                                  # 되풀이해도 개체를 잘못 놓지 않는다
        with hangulcom.running("!TestObject.") as found:
            assert len(found) == 1
            book = found[0]
            book.call("RemoveAll")
            book.put("CompareMode", 1)
            assert book.get("CompareMode") == 1
            book.call("Add", "이름", "한글 😀 글")         # 글, 차례(거꾸로 넣기)
            book.call("Add", 3, True)
            book.call("Add", "나", book)                 # 개체를 넘기고 돌려받기
            assert book.get("Count") == 3 and book.call("Exists", "이름") is True and book.call("Exists", "없음") is False
            assert book.call("Item", "이름") == "한글 😀 글" and book.call("Item", 3) is True
            assert book.call("Item", "나").get("Count") == 3
            book.call("RemoveAll")
            with pytest.raises(HangulError, match="쓸 수 없습니다"):
                book.call("NoSuchThing")


@windows
def test_says_when_no_hangul_is_open():
    with pytest.raises(HangulError, match="열려 있는 한글 문서가 없습니다"):
        hangulcom.run("sum")
