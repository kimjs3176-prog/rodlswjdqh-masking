"""여러 프로세스 처리: 결과가 한 프로세스 처리와 같은지."""

import openpyxl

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
    pool = workers.get_pool()
    assert pool is not None and workers.worker_count() >= 1
    try:
        parallel = list(pool.map(scan_file, files))
        masked = [pool.submit(mask_file, f, tmp_path / f"out_{f.name}", MaskOptions()).result() for f in files]
    finally:
        workers.shutdown()
    serial = [scan_file(f) for f in files]
    assert [len(r.findings) for r in parallel] == [len(r.findings) for r in serial] == [2] * 6
    assert all(r.remaining == 0 and r.output.exists() for r in masked)
