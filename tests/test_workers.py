"""여러 프로세스 처리와 쪽 미리보기 좌표."""

import time

import openpyxl
import pymupdf as fitz
import pytest

from pdf_masker import workers
from pdf_masker.masker import MaskOptions, mask_file, scan_file


def make(tmp_path, n):
    paths = []
    for i in range(n):
        p = tmp_path / f"b{i}.xlsx"
        wb = openpyxl.Workbook()
        wb.active.append([f"010-1234-{i:04d}", "900101-1234567"])
        wb.save(p)
        paths.append(p)
    return paths


def test_pool_matches_serial(tmp_path):
    files = make(tmp_path, 6)
    pool = workers.new_pool(2)
    assert pool is not None and workers.worker_count() >= 1
    try:
        parallel = list(pool.map(scan_file, files))
        masked = [pool.submit(mask_file, f, tmp_path / f"out_{f.name}", MaskOptions()).result() for f in files]
    finally:
        pool.shutdown()
    serial = [scan_file(f) for f in files]
    assert [len(r.findings) for r in parallel] == [len(r.findings) for r in serial] == [2] * 6
    assert all(r.remaining == 0 and r.output.exists() for r in masked)


def test_terminate_stops_running_worker():
    pool = workers.new_pool(1)
    pool.submit(time.sleep, 60)
    deadline = time.time() + 30
    while not pool._processes and time.time() < deadline:
        time.sleep(0.05)
    procs = list(pool._processes.values())
    assert procs
    t = time.time()
    workers.terminate(pool)
    assert time.time() - t < 10
    assert not any(p.is_alive() for p in procs)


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


def test_scan_locked_pdf_with_password(tmp_path):
    src = tmp_path / "locked.pdf"
    doc = fitz.open()
    doc.new_page().insert_text((72, 100), "010-1234-5678", fontname="helv")
    doc.save(src, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="owner")
    doc.close()
    with pytest.raises(PermissionError):
        scan_file(src)
    assert len(scan_file(src, None, "1234").findings) == 1
