# SPDX-License-Identifier: AGPL-3.0-or-later
"""exe 로 묶을 때의 시작점. 더블클릭하면 창이 열린다."""

import os
import subprocess
import sys

FLAGS = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def restart_clean() -> bool:
    """1.17.0 까지의 업데이트가 켠 프로그램이면 곧바로 깨끗하게 다시 켠다 (True 면 여기서 끝낸다).

    그 버전들은 앞 프로그램의 임시 폴더를 물려주고, 끝나면서 그 폴더를 지운다. 아무 표시 없이 켜므로
    업데이트 직후에만 있는 .old.exe 로 알아본다. 지워지는 중일 수 있어 다른 모듈을 불러오기 전에 부른다.
    """
    if not getattr(sys, "frozen", False) or len(sys.argv) > 1:
        return False
    if not os.path.exists(os.path.splitext(sys.executable)[0] + ".old.exe"):
        return False
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    try:
        subprocess.Popen([sys.executable, "--clean"], cwd=os.path.dirname(sys.executable), env=env, close_fds=True, creationflags=FLAGS)
    except OSError:
        return False
    return True


def selftest() -> int:
    """빌드 검증용: 글자 PDF, 스캔(그림) PDF, 엑셀을 만들어 마스킹이 되는지 확인한다."""
    import tempfile
    from pathlib import Path

    import pymupdf

    from pdf_masker.masker import mask_pdf

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        text_pdf, scan_pdf = tmp / "text.pdf", tmp / "scan.pdf"

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 100), "Tel 010-1234-5678  ID 900101-1234567", fontsize=12)
        doc.save(text_pdf)
        scan = pymupdf.open()
        scan.new_page().insert_image(page.rect, pixmap=page.get_pixmap(dpi=150))
        scan.save(scan_pdf)
        scan.close()
        doc.close()

        r1 = mask_pdf(text_pdf, tmp / "text_out.pdf")
        with pymupdf.open(tmp / "text_out.pdf") as out:
            text = out[0].get_text()
        if len(r1.findings) != 2 or r1.remaining or "1234567" in text:
            return 1

        r2 = mask_pdf(scan_pdf, tmp / "scan_out.pdf")
        if r2.ocr_error or r2.ocr_pages != [1] or len(r2.findings) != 2 or r2.remaining:
            return 2

        import openpyxl

        from pdf_masker.masker import mask_file

        wb = openpyxl.Workbook()
        wb.active.append(["900101-1234567", 1012345678])
        wb.save(tmp / "book.xlsx")
        r3 = mask_file(tmp / "book.xlsx", tmp / "book_out.xlsx")
        row = [c.value for c in openpyxl.load_workbook(tmp / "book_out.xlsx").active[1]]
        if r3.remaining or row != ["******-*******", "***********"]:
            return 3

        import zipfile

        section = '<hs:sec xmlns:hp="p"><hp:p><hp:run><hp:t>ID 900101-</hp:t></hp:run><hp:run><hp:t>1234567</hp:t></hp:run></hp:p></hs:sec>'
        with zipfile.ZipFile(tmp / "doc.hwpx", "w") as z:
            z.writestr("mimetype", "application/hwp+zip")
            z.writestr("Contents/section0.xml", section)
        r4 = mask_file(tmp / "doc.hwpx", tmp / "doc_out.hwpx")
        body = zipfile.ZipFile(tmp / "doc_out.hwpx").read("Contents/section0.xml").decode("utf-8")
        if r4.remaining or len(r4.findings) != 1 or "1234567" in body or "<hp:t>*******</hp:t>" not in body:
            return 5

        # 엑셀 속 그림이 저장 뒤에도 남는지 (Pillow 가 빠지면 사라짐)
        import io

        import zipfile
        from openpyxl.drawing.image import Image

        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 120), False)
        pix.set_rect(pix.irect, (230, 230, 230))
        wb = openpyxl.Workbook()
        wb.active.add_image(Image(io.BytesIO(pix.tobytes("png"))), "B2")
        wb.save(tmp / "pic.xlsx")
        mask_file(tmp / "pic.xlsx", tmp / "pic_out.xlsx")
        if not any("media/" in n for n in zipfile.ZipFile(tmp / "pic_out.xlsx").namelist()):
            return 7

        # 여러 프로세스 처리 (exe 안에서 하위 프로세스가 제대로 뜨는지)
        from pdf_masker import workers
        from pdf_masker.masker import scan_file

        pool = workers.get_pool()
        if pool is None:
            return 8
        results = list(pool.map(scan_file, [tmp / "text.pdf", tmp / "book.xlsx"]))
        workers.shutdown()
        if [len(r.findings) for r in results] != [2, 2]:
            return 8

    # 라이선스 고지가 exe 에 들어갔는지 확인 (빌드 때 만든 LICENSES.txt)
    from pdf_masker.about import license_text

    if getattr(sys, "frozen", False):
        text = license_text()
        if "GNU AFFERO GENERAL PUBLIC LICENSE" not in text or "openpyxl" not in text or "Apache License" not in text:
            return 6

    # 끌어다 놓기 구성 요소가 exe 에 제대로 들어갔는지 확인
    from pdf_masker.gui import App, make_root

    root = make_root()
    root.withdraw()
    ui = App(root)
    ok = ui.dnd
    # 통합 앱이 넘긴 합성 PDF는 목록에만 올라가고 사용자가 누를 때까지 검사하지 않는다.
    import json
    import uuid

    from pdf_masker.open_request import take_paths

    with tempfile.TemporaryDirectory() as folder:
        sample = Path(folder) / "가상 문서.pdf"
        sample.touch()
        request = Path(tempfile.gettempdir()) / f"mask-open-{uuid.uuid4().hex}.json"
        request.write_text(json.dumps({"version": 1, "files": [str(sample)]}), encoding="utf-8")
        ui._add(take_paths(str(request)), scan=False)
        if request.exists() or ui.files != [sample] or ui.info[sample]["state"] != "awaiting_review":
            root.destroy()
            return 24
        ui.rescan()
        if ui.info[sample]["state"] != "awaiting_review" or not ui.scan_jobs.empty():
            root.destroy()
            return 25
    root.destroy()
    if not ok:
        return 4
    return 0


def update_selftest() -> int:
    """빌드 검증용: 이 exe 가 자기 자신을 업데이트하는 과정을 인터넷 없이 시험한다.

    1) 체크섬이 틀린 파일은 거부하고 흔적을 남기지 않는지  2) 맞는 파일은 내려받아 자기 자리에 놓고,
    실행 중인 자신은 .old 로 옮겨지는지. (새 exe 를 켜는 일은 relaunch_selftest 가 시험한다)
    """
    import hashlib
    import tempfile
    from pathlib import Path

    from pdf_masker import updates

    exe = updates.current_exe()
    if exe is None:
        return 20
    data = exe.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / updates.EXE_NAME
        src.write_bytes(data)
        sums = Path(tmp) / updates.SUMS_NAME
        release = updates.Release("99.0.0", "", assets={updates.EXE_NAME: src.as_uri(), updates.SUMS_NAME: sums.as_uri()})

        sums.write_text(f"{'0' * 64}  {updates.EXE_NAME}\n", encoding="ascii")
        try:
            updates.download(release, exe.parent)
            return 21                                   # 틀린 체크섬인데 받아들임
        except updates.UpdateError:
            pass
        if any(exe.parent.glob("*.new.exe")):
            return 22                                   # 거부한 파일이 남음

        sums.write_text(f"{hashlib.sha256(data).hexdigest()}  {updates.EXE_NAME}\n", encoding="ascii")
        new = updates.download(release, exe.parent)
        updates.install(new, exe, launch=False)
    if not exe.exists() or not updates.old_path(exe).exists():
        return 23
    return 0


def relaunch_selftest(old_way: bool) -> int:
    """빌드 검증용: 업데이트를 마친 프로그램처럼 자기를 다시 켜고 끝난다. 다시 켜진 쪽이 report_selftest 를 한다."""
    import time
    from pathlib import Path

    if old_way:                                 # 1.17.0 까지가 켜던 방식 그대로
        subprocess.Popen([sys.executable], cwd=os.path.dirname(sys.executable), close_fds=True, creationflags=FLAGS)
    else:
        from pdf_masker.updates import start

        start(Path(sys.executable))
    time.sleep(3)
    return 0


def report_selftest(path: str) -> int:
    """다시 켜진 뒤: 앞 프로그램의 임시 폴더가 지워질 때까지 기다렸다가 마스킹·글자 인식·화면을 시험하고 결과를 적는다."""
    import time
    import traceback

    time.sleep(8)
    try:
        result = str(selftest())
    except BaseException:                       # noqa: BLE001 — 빠진 파일이 무엇인지 빌드 기록에 남긴다
        result = traceback.format_exc()
    with open(path, "w", encoding="utf-8") as f:
        f.write(result)
    return 0


if __name__ == "__main__":
    if restart_clean():
        sys.exit(0)
    import multiprocessing

    # exe 에서 여러 프로세스로 처리할 때 필요 (하위 프로세스면 여기서 일을 하고 끝난다)
    multiprocessing.freeze_support()
    if "--update-selftest" in sys.argv:
        sys.exit(update_selftest())
    if "--relaunch-selftest" in sys.argv:
        sys.exit(relaunch_selftest("old" in sys.argv))
    if os.environ.get("PDF_MASKER_RELAUNCH_REPORT") and sys.argv[1:] in ([], ["--clean"]):
        sys.exit(report_selftest(os.environ["PDF_MASKER_RELAUNCH_REPORT"]))
    if "--cleanup-old" in sys.argv:
        from pdf_masker import updates

        sys.exit(0 if updates.cleanup_old() else 10)
    if "--check-update" in sys.argv:
        # 빌드 검증용: exe 안에서 HTTPS 로 새 버전 확인이 되는지 (인증서 등)
        from pdf_masker import updates

        status, release, reason = updates.check()
        sys.exit(0 if status in ("new", "latest") else 9)
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from pdf_masker.gui import run

    if len(sys.argv) == 3 and sys.argv[1] == "--open-request":
        from pdf_masker.open_request import take_paths

        try:
            paths = take_paths(sys.argv[2])
        except (OSError, ValueError):
            paths = []
        run(paths, open_error=not paths)
    else:
        run()
