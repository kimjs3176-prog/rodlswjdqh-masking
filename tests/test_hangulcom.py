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
        hangulcom.run(["sum", "FileClose"])
    # 화면의 단추는 모두 실행할 수 있는 이름이어야 한다
    from pathlib import Path
    page = (Path(hangulcom.__file__).parent / "web" / "writepage.js").read_text("utf-8")
    import re
    names = re.findall(r"\['([a-z_]+)', '", page.split("const QUICK")[1].split("const saved")[0])
    assert len(names) > 20 and set(names) == set(hangulcom.ACTIONS)


def test_runs_a_set_in_order():
    log = []
    hangulcom.run_in(Fake(log), ["even", "head"])
    assert [x[1] for x in log] == ["TableDistributeCellWidth", "TableDistributeCellHeight", "TableCellAlignCenterCenter", "CharShapeBold"]
    log = []
    with pytest.raises(HangulError, match="2번째 기능에서 멈췄습니다. 앞의 1가지는"):
        hangulcom.run_in(Fake(log, fail=("TableMergeCell",)), ["tight", "merge", "center"])
    assert len(log) == 2                                # 멈춘 뒤의 것은 하지 않는다

    class Quiet(Fake):                                  # 결과를 알려 주지 않는 기능
        def get(self, name):
            return self

        def call(self, name, *args):
            return None
    hangulcom.act(Quiet([]), "sum")


def test_version_and_find():
    assert hangulcom.version_name("13, 0, 0, 2151") == "한글 2024 (13.0.0.2151)"
    assert hangulcom.version_name("") == "한글" and hangulcom.version_name("9, 1") == "한글 (9.1)"
    log = []
    assert hangulcom._search(Fake(log), "RepeatFind", "○○○○")
    assert log[-1] == ("Execute", "RepeatFind", "HSet") and not any(x[1] == "ReplaceString" for x in log)
    assert not hangulcom._search(Fake([], fail=("RepeatFind",)), "RepeatFind", "없음")


@pytest.mark.parametrize("handles, picked", [([7], 0), ([None], 0), ([7, 5], 1), ([7, 8], None)])
def test_picks_the_front_window_only(monkeypatch, handles, picked):
    """앞에 있는 창의 한글에만, 살핀 그 문서에만 한다."""
    from contextlib import contextmanager, nullcontext
    fronts, apps = [], []

    class Desk:
        def ready_window(self, programs):
            return 5

        def title(self, window):
            return "계획.hwpx - 한글"

        def front(self, window):
            fronts.append(window)

    class App:
        def __init__(self, handle):
            self.handle = handle

        def get(self, name):
            return self.handle if name == "WindowHandle" else self

    @contextmanager
    def running(prefix):
        yield apps
    apps += [App(x) for x in handles]
    monkeypatch.setattr(hangulcom.hangul, "_turn", nullcontext)
    monkeypatch.setattr(hangulcom.hangul, "_Desk", Desk)
    monkeypatch.setattr(hangulcom, "running", running)
    if picked is None:
        with pytest.raises(HangulError, match="여러 개"), hangulcom._hangul():
            pass
        assert not fronts
        return
    with hangulcom._hangul(only="계획.hwpx") as app:
        assert app is apps[picked] and app.document == "계획.hwpx" and fronts == [5]
    with pytest.raises(HangulError, match="고치지 않았습니다"), hangulcom._hangul(only="다른 문서.hwpx"):
        pass
    assert fronts == [5]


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
        def run(self, names):
            got.append(names)
            raise HangulError("지금 자리에서는 할 수 없습니다.")

        def whole_text(self):
            return {"name": "계획.hwpx", "text": "가"}

        def link(self):
            return {"name": "계획.hwpx", "version": "한글"}

        def find(self, text, document):
            got.append((text, document))

        def replace(self, pairs, document):
            got.append((pairs, document))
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
        assert call("hangul_run", {"names": ["sum", "head"]}) == (400, {"error": "지금 자리에서는 할 수 없습니다."})
        for bad in (None, [], "sum", ["sum"] * 21):
            assert call("hangul_run", {"names": bad})[0] == 400
        assert call("hangul_text") == (200, {"name": "계획.hwpx", "text": "가"}) and call("hangul_link")[1]["version"] == "한글"
        assert call("hangul_find", {"text": "○○○○", "document": "계획.hwpx"}) == (200, {})
        for bad in ("", "가\n나", "^n", "가" * 201):
            assert call("hangul_find", {"text": bad})[0] == 400
        assert call("hangul_replace", {"pairs": [["금번", "이번"]], "document": "계획.hwpx"}) == (200, {"done": 1})
        for bad in (None, [], [["가"]], [["", "나"]], [["가\n", "나"]], [["^n", "나"]], ["가나"], [[1, 2]]):
            assert call("hangul_replace", {"pairs": bad})[0] == 400, bad
        assert call("hangul_table", {"rows": [["가", "1"]], "right": [1], "head": True})[0] == 200
        for bad in ([], [["가"], ["나", "다"]], [[1]], [["가"] * 30] * 30):
            assert call("hangul_table", {"rows": bad})[0] == 400
        assert got == [["sum", "head"], ("○○○○", "계획.hwpx"), ([["금번", "이번"]], "계획.hwpx"), ([["가", "1"]], [1], True)]
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우가 아닌 곳")
def test_only_on_windows():
    with pytest.raises(HangulError, match="Windows"):
        hangulcom.run(["sum"])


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
        hangulcom.run(["sum"])
