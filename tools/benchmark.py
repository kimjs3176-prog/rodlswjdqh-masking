# SPDX-License-Identifier: AGPL-3.0-or-later
"""여러 파일 처리 속도 측정.

형식마다 개인정보가 든 시험 파일을 만들고, 검사(scan)와 마스킹(mask) 시간을 잰다.
사용: python tools/benchmark.py [파일 수(형식별, 기본 20)] [작업 폴더]
"""

from __future__ import annotations

import statistics
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import openpyxl  # noqa: E402
import pymupdf as fitz  # noqa: E402

from pdf_masker.masker import MaskOptions, mask_file, scan_file  # noqa: E402

LINES = ["개인정보 수집·이용 동의서", "성명: 홍길동", "주민등록번호: 900101-1234567", "휴대전화: 010-1234-5678",
         "이메일: hong@example.com", "주소: 서울특별시 종로구 세종대로 209", "계좌: 110-123-456789"]


def make_pdf(path: Path, pages: int = 5) -> None:
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page()
        for i, line in enumerate(LINES * 3):
            page.insert_text((60, 60 + i * 30), line, fontname="korea", fontsize=11)
    doc.save(path)


def make_scan(path: Path, pages: int = 2) -> None:
    src = fitz.open()
    page = src.new_page()
    for i, line in enumerate(LINES):
        page.insert_text((60, 80 + i * 34), line, fontname="korea", fontsize=12)
    pix = page.get_pixmap(dpi=150)
    doc = fitz.open()
    for _ in range(pages):
        p = doc.new_page()
        p.insert_image(p.rect, pixmap=pix)
    doc.save(path)


def make_xlsx(path: Path, rows: int = 500) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["성명", "주민등록번호", "휴대전화", "이메일", "주소"])
    for i in range(rows):
        ws.append([f"홍길{i % 10}", f"9001{i % 10:02d}-1234567", f"010-1234-{i:04d}", f"user{i}@example.com",
                   "서울특별시 종로구 세종대로 209"])
    wb.save(path)


def make_hwpx(path: Path, paragraphs: int = 300) -> None:
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
    body = "".join(f"<hp:p><hp:run><hp:t>{LINES[i % len(LINES)]}</hp:t></hp:run></hp:p>" for i in range(paragraphs))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", f"<hs:sec {ns}>{body}</hs:sec>")


def make_docx(path: Path, paragraphs: int = 300) -> None:
    try:
        import docx
    except ImportError:
        return
    d = docx.Document()
    for i in range(paragraphs):
        d.add_paragraph(LINES[i % len(LINES)])
    d.save(path)


MAKERS = {
    "PDF (글자, 5쪽)": (".pdf", make_pdf),
    "PDF (스캔, 2쪽, OCR)": (".pdf", make_scan),
    "엑셀 (500줄)": (".xlsx", make_xlsx),
    "한글 hwpx (300문단)": (".hwpx", make_hwpx),
    "워드 docx (300문단)": (".docx", make_docx),
}


def timed(fn) -> float:
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start


def main(count: int, work: Path) -> None:
    opts = MaskOptions()
    print(f"형식별 {count}개씩, 작업 폴더 {work}")
    print(f"{'형식':<24}{'검사 평균':>10}{'마스킹 평균':>12}{'마스킹 합계':>12}{'건수/파일':>10}")
    total = 0.0
    for name, (suffix, maker) in MAKERS.items():
        files = []
        for i in range(count):
            path = work / f"{name.split()[0]}_{i:03d}{suffix}"
            maker(path)
            if path.exists():
                files.append(path)
        if not files:
            print(f"{name:<24}  (만들 수 없음 — 필요한 시험 도구가 없음)")
            continue
        scans = [timed(lambda f=f: scan_file(f, opts)) for f in files]
        masks, found = [], 0
        for f in files:
            out = work / "out" / f.name
            out.parent.mkdir(exist_ok=True)
            start = time.perf_counter()
            result = mask_file(f, out, opts)
            masks.append(time.perf_counter() - start)
            found += len(result.findings)
            assert result.remaining == 0, (f, result.remaining)
        total += sum(masks)
        print(f"{name:<24}{statistics.mean(scans):>9.2f}s{statistics.mean(masks):>11.2f}s"
              f"{sum(masks):>11.1f}s{found // len(files):>10}")
    print(f"마스킹 전체 합계 {total:.1f}s")


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    if len(sys.argv) > 2:
        main(n, Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            main(n, Path(tmp))
