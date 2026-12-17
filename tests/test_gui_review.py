"""창 프로그램 검토에서 나온 문제들: 결과 파일 겹침, 돌아간 쪽 좌표, 풀 고장 뒤 중복 처리, 창 크기 등.

계산은 workers 에 있어 tkinter 없이 시험한다. 창(App)을 띄우는 시험은 tkinter·화면이 없으면 건너뛴다.
"""

import os
import threading
import time
from concurrent.futures import Future
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import openpyxl
import pymupdf as fitz
import pytest

from pdf_masker import workers
from pdf_masker.masker import MaskOptions, MaskResult, mask_file, scan_file


# ---------------------------------------------------------------- 결과 파일 이름 (같은 이름 덮어쓰기)

def test_plan_outputs_same_name_different_folders(tmp_path):
    a = tmp_path / "a" / "명단.pdf"
    b = tmp_path / "b" / "명단.pdf"
    c = tmp_path / "c" / "명단.pdf"
    out = tmp_path / "out"
    plan = workers.plan_outputs([a, b, c], out)
    assert plan[a] == out / "명단_마스킹.pdf"
    assert plan[b] == out / "명단_마스킹(2).pdf"
    assert plan[c] == out / "명단_마스킹(3).pdf"
    assert len(set(plan.values())) == 3


def test_plan_outputs_default_folder_unchanged(tmp_path):
    a = tmp_path / "a" / "명단.pdf"
    b = tmp_path / "b" / "명단.pdf"
    plan = workers.plan_outputs([a, b], None)
    assert plan == {a: a.parent / "명단_마스킹.pdf", b: b.parent / "명단_마스킹.pdf"}


def test_plan_outputs_never_overwrites_an_input(tmp_path):
    a = tmp_path / "x.pdf"
    already = tmp_path / "x_마스킹.pdf"         # 사용자가 직접 넣은 파일
    plan = workers.plan_outputs([a, already], None)
    assert plan[a] != already
    assert plan[a] == tmp_path / "x_마스킹(2).pdf"
    assert plan[already] == tmp_path / "x_마스킹_마스킹.pdf"


def test_plan_outputs_ignores_case(tmp_path):
    a = tmp_path / "a" / "Report.xlsx"
    b = tmp_path / "b" / "report.xlsx"
    plan = workers.plan_outputs([a, b], tmp_path / "out")
    assert plan[a].name.lower() != plan[b].name.lower()


# ---------------------------------------------------------------- 마스킹 실행 (풀 고장 뒤 중복 처리)

class _BrokenAfterFirst:
    """첫 작업만 끝내고, 나머지는 프로세스가 죽은 것처럼 BrokenProcessPool 로 끝나는 가짜 풀."""

    def __init__(self):
        self.n = 0

    def submit(self, fn, *args):
        f = Future()
        if self.n == 0:
            f.set_result(fn(*args))
        else:
            f.set_exception(BrokenProcessPool("죽음"))
        self.n += 1
        return f


def _fake_mask(calls):
    def mask(src, dst, opts=None, password=None, overrides=None):
        calls.append(src)
        r = MaskResult(source=Path(src), output=Path(dst))
        return r
    return mask


def test_broken_pool_does_not_redo_finished_files(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "_pool", None)
    monkeypatch.setattr(workers, "_failed", False)      # reset_pool 이 바꾼 값을 시험 뒤 되돌린다
    files = [tmp_path / f"f{i}.pdf" for i in range(4)]
    outputs = workers.plan_outputs(files, tmp_path / "out")
    calls, events = [], []
    workers.mask_files(files, outputs, MaskOptions(), report=lambda k, s, v: events.append((k, s)),
                       pool=_BrokenAfterFirst(), mask_fn=_fake_mask(calls))
    finished = [s for k, s in events if k in ("masked", "mask_error")]
    assert sorted(finished) == sorted(files)            # 파일마다 꼭 한 번
    assert calls.count(files[0]) == 1                    # 풀에서 끝난 파일은 다시 가리지 않음
    assert sorted(calls) == sorted(files)


def test_mask_files_stops_when_cancelled(tmp_path):
    files = [tmp_path / f"f{i}.pdf" for i in range(3)]
    cancel = threading.Event()
    calls = []

    def mask(src, dst, *a):
        calls.append(src)
        cancel.set()                                     # 첫 파일 뒤 창을 닫음
        return MaskResult(source=Path(src), output=Path(dst))

    workers.mask_files(files, workers.plan_outputs(files), MaskOptions(), report=lambda *a: None,
                       cancel=cancel, mask_fn=mask)
    assert calls == [files[0]]


def test_same_named_files_into_one_folder_are_both_kept(tmp_path):
    files = []
    for i, folder in enumerate(("가", "나")):
        p = tmp_path / folder / "명단.xlsx"
        p.parent.mkdir()
        wb = openpyxl.Workbook()
        wb.active.append([f"010-1234-000{i}"])
        wb.save(p)
        files.append(p)
    out = tmp_path / "out"
    out.mkdir()
    outputs = workers.plan_outputs(files, out)
    results = []
    workers.mask_files(files, outputs, MaskOptions(),
                       report=lambda k, s, v: k == "masked" and results.append(v))
    assert sorted(p.name for p in out.iterdir()) == ["명단_마스킹(2).xlsx", "명단_마스킹.xlsx"]
    assert len({r.output for r in results}) == 2


def test_terminate_stops_running_worker(monkeypatch):
    workers.shutdown()
    monkeypatch.setattr(workers, "_failed", False)
    pool = workers.get_pool()
    if pool is None:
        pytest.skip("프로세스를 띄울 수 없는 환경")
    pool.submit(time.sleep, 60)
    deadline = time.time() + 30
    while not pool._processes and time.time() < deadline:
        time.sleep(0.05)
    procs = list(pool._processes.values())
    assert procs
    t = time.time()
    workers.terminate()
    assert time.time() - t < 10
    assert not any(p.is_alive() for p in procs)
    assert workers._pool is None


# ---------------------------------------------------------------- 돌아간 쪽(/Rotate) 미리보기 좌표

def _rotated_pdf(path, rotation=90):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Tel 010-1234-5678", fontname="helv")
    page.insert_text((72, 140), "RRN 900101-1234567", fontname="helv")
    page.set_rotation(rotation)
    doc.save(path)
    doc.close()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_view_coordinates_match_pymupdf(tmp_path, rotation):
    src = tmp_path / "r.pdf"
    _rotated_pdf(src, rotation)
    with fitz.open(src) as doc:
        page = doc[0]
        r = page.search_for("900101-1234567")[0]
        zoom = 1.7
        want = (r * page.rotation_matrix) * zoom
        got = workers.page_to_view(r, tuple(page.rotation_matrix), zoom)
        assert got == pytest.approx([want.x0, want.y0, want.x1, want.y1], abs=0.01)
        back = workers.view_to_page(got[2], got[3], got[0], got[1], tuple(page.derotation_matrix), zoom)
        assert back == pytest.approx(list(r), abs=0.01)


def test_dragged_area_on_rotated_page_masks_what_was_shown(tmp_path):
    """/Rotate 90 쪽에서 화면에 보이는 주민번호를 둘러 끌면, 그 주민번호가 가려져야 한다."""
    src = tmp_path / "rot90.pdf"
    _rotated_pdf(src, 90)
    with fitz.open(src) as doc:
        page = doc[0]
        zoom = min(620 / page.rect.width, 680 / page.rect.height)
        rrn = page.search_for("RRN 900101-1234567")[0]
        shown = (rrn * page.rotation_matrix) * zoom        # 사용자가 화면에서 본 자리
        derot = tuple(page.derotation_matrix)
    area = workers.view_to_page(shown.x0 - 2, shown.y0 - 2, shown.x1 + 2, shown.y1 + 2, derot, zoom)
    out = tmp_path / "out.pdf"
    mask_file(src, out, MaskOptions(kinds=[], keywords=[]), overrides={0: {"exclude": [], "add": [area]}})
    with fitz.open(out) as doc:
        text = doc[0].get_text()
    assert "900101" not in text
    assert "010-1234-5678" in text


# ---------------------------------------------------------------- 창 크기

def test_fit_window_small_laptop():
    w, h, mw, mh, small = workers.fit_window(1180, 780, 980, 660, 1366, 768)
    assert h <= 768 - 80 and mh <= h and w <= 1366 and small


def test_fit_window_big_screen_unchanged():
    assert workers.fit_window(1180, 780, 980, 660, 1920, 1080) == (1180, 780, 980, 660, False)


# ---------------------------------------------------------------- 암호 PDF

def test_needs_password_and_scan_with_password(tmp_path):
    src = tmp_path / "locked.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((72, 100), "010-1234-5678", fontname="helv")
    doc.save(src, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="owner")
    doc.close()
    assert workers.needs_password(src)
    with pytest.raises(PermissionError):
        scan_file(src)
    assert len(scan_file(src, None, "1234").findings) == 1
    assert not workers.needs_password(tmp_path / "x.xlsx")


# ---------------------------------------------------------------- 창 (tkinter·화면이 있을 때만)

@pytest.fixture
def app(monkeypatch):
    tk = pytest.importorskip("tkinter")
    if os.name != "nt" and not os.environ.get("DISPLAY"):
        pytest.skip("화면(DISPLAY)이 없음")
    from pdf_masker import gui

    monkeypatch.setattr(workers, "get_pool", lambda: None)   # 시험에서는 한 스레드로
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("창을 띄울 수 없음")
    a = gui.App(root)
    root.update()
    yield a
    a._closing = True
    try:
        root.destroy()
    except tk.TclError:
        pass


def _pump(app, sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        app.master.update()
        time.sleep(0.01)


def test_ledger_export_locked_file_shows_message(app, monkeypatch, tmp_path):
    from pdf_masker import gui

    monkeypatch.setattr(gui, "read_ledger", lambda: [{"원본 파일": "a"}])
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "x.xlsx"))

    def locked(_):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(gui, "export_ledger", locked)
    shown = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda title, text, **k: shown.append(text))
    app.export_ledger()                                   # 예외가 밖으로 새지 않는다
    assert shown and "엑셀에서 파일을 닫고 다시 시도하세요" in shown[0]

    monkeypatch.setattr(gui, "export_ledger", lambda _: (_ for _ in ()).throw(OSError("디스크 가득")))
    app.export_ledger()
    assert len(shown) == 2 and "디스크 가득" in shown[1]


def test_scan_result_does_not_overwrite_masking_state(app, tmp_path):
    p = tmp_path / "a.pdf"
    app.files.append(p)
    app.info[p] = {"state": "masking"}
    res = MaskResult(source=p, output=None)
    app._handle_msg(("scan", app.scan_gen, p, res, None))
    assert app.info[p]["state"] == "masking"
    assert app.info[p]["scan"] is res


def test_drain_survives_a_bad_message(app):
    calls = []
    app.msgs.put(("masked", Path("x.pdf"), None))         # 결과가 None: 처리 중 오류
    app.msgs.put(("upd_note", "다음 소식"))
    orig = app._write
    app._write = lambda text: (calls.append(text), orig(text))
    app._drain()
    assert any("다음 소식" in c for c in calls)            # 뒤 소식도 처리됨
    assert app.tk.call("after", "info")                    # 다음 차례도 예약됨


def test_drain_only_rerenders_selected_file(app, tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    for p in (a, b):
        app.files.append(p)
        app.info[p] = {"state": "queued"}
    app.selected = a
    app.refresh()
    rendered = []
    orig = app._render_result
    app._render_result = lambda: (rendered.append(app.selected), orig())
    app.msgs.put(("scan", app.scan_gen, b, MaskResult(source=b, output=None), None))
    app._drain()
    assert rendered == []                                  # 다른 파일 소식에는 결과 칸을 그대로 둔다
    app.msgs.put(("scan", app.scan_gen, a, MaskResult(source=a, output=None), None))
    app._drain()
    assert rendered == [a]


def test_close_removes_only_unfinished_outputs(app, tmp_path):
    done_src, todo_src, old_src = tmp_path / "a.pdf", tmp_path / "b.pdf", tmp_path / "c.pdf"
    done_dst, todo_dst, old_dst = tmp_path / "a_m.pdf", tmp_path / "b_m.pdf", tmp_path / "c_m.pdf"
    old_dst.write_bytes(b"old")                          # 예전에 만든 결과, 이번엔 손대지 않음
    app._outputs = {done_src: done_dst, todo_src: todo_dst, old_src: old_dst}
    app._outputs_before = {done_dst: None, todo_dst: None, old_dst: old_dst.stat().st_mtime_ns}
    done_dst.write_bytes(b"ok")
    todo_dst.write_bytes(b"half")                         # 쓰다 만 파일
    app.info = {done_src: {"state": "masked"}, todo_src: {"state": "masking"}, old_src: {"state": "masking"}}
    removed = app._remove_partial_outputs()
    assert removed == [todo_dst]
    assert done_dst.exists() and old_dst.exists() and not todo_dst.exists()
