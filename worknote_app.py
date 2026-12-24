# SPDX-License-Identifier: AGPL-3.0-or-later
"""서무비서를 exe 로 묶을 때의 시작점. 더블클릭하면 창이 열린다."""

import os
import subprocess
import sys


def clean_env() -> dict:
    """묶인 exe 가 자기 자신을 다시 켤 때 쓸 환경.

    PyInstaller 는 exe 가 켠 같은 exe 를 '딸린 프로세스'로 보고 풀어 둔 임시 폴더(_MEI…)를 함께 쓰게 한다.
    앞 프로그램이 끝나며 그 폴더를 지우면 화면 파일이 사라지므로, 물려받은 표시를 떼고 새로 풀게 한다.
    """
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def restart_clean() -> bool:
    """1.9.0 까지의 업데이트가 켠 프로그램이면(앞 프로그램의 임시 폴더를 물려받았다) 곧바로 깨끗하게 다시 켠다.

    임시 폴더가 지워지는 중일 수 있으므로 다른 모듈을 불러오기 전에 부른다.
    """
    if not getattr(sys, "frozen", False) or "--after-update" not in sys.argv or "--clean" in sys.argv:
        return False
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        subprocess.Popen([sys.executable, "--after-update", "--clean"], cwd=os.path.dirname(sys.executable), env=clean_env(), close_fds=True, creationflags=flags)
    except OSError:
        return False
    return True


def play_old() -> int:
    """빌드 검증용: 1.9.0 까지의 방식 그대로 자기를 다시 켜고 끝난다. 다시 켜진 프로그램의 화면이 나와야 한다."""
    import time

    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([sys.executable, "--after-update"], cwd=os.path.dirname(sys.executable), close_fds=True, creationflags=flags)
    time.sleep(3)
    return 0


def selftest() -> int:
    """빌드 검증용: 저장·찾기·화면 서버가 exe 안에서 되는지 확인한다. 사용자 자료는 건드리지 않는다."""
    import tempfile
    import zipfile
    from pathlib import Path

    from worknote import filesearch
    from worknote.store import Store

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "자료").mkdir()
        store = Store(tmp / "자료" / "t.db")
        cid = store.add("contacts", name="홍길동", mobile="010-1234-5678")
        if [r["id"] for r in store.all("contacts", "ㅎㄱㄷ 12345678")] != [cid]:
            return 1
        mid = store.add("meetings", title="주간 회의", date="2026-01-05 10:00")
        store.add("actions", meeting_id=mid, task="자료 보내기", owner="홍길동")
        if "자료 보내기 (홍길동)" not in store.meeting_text(mid):
            return 2
        from datetime import date

        from worknote import remind

        store.add("actions", meeting_id=0, task="정산", due="2026-01-05")
        if remind.message(remind.pending(store.path, date(2026, 1, 5)), date(2026, 1, 5)) != ("할 일: 오늘까지 1건", "오늘까지: 정산"):
            return 24
        store.export_contacts(tmp / "c.csv")
        if store.import_contacts(tmp / "c.csv") != (0, 1):
            return 3

        docs = tmp / "문서"
        docs.mkdir()
        (docs / "출장 보고서.txt").write_text("예산 집행 내역", encoding="utf-8")
        with zipfile.ZipFile(docs / "계획.docx", "w") as z:
            z.writestr("word/document.xml", "<w:p><w:t>예산 </w:t><w:t>집행</w:t></w:p>")
        if [h.name for h in filesearch.search([docs], "보고서")] != ["출장 보고서.txt"]:
            return 4
        if sorted(h.name for h in filesearch.search([docs], "예산 집행", content=True)) != ["계획.docx", "출장 보고서.txt"]:
            return 5

        # PDF 를 읽는 구성 요소가 exe 에 들어갔는지
        if not filesearch.PDF_OK:
            return 8
        import pymupdf

        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Budget plan 2026")
            pdf.save(str(docs / "plan.pdf"))
        if [h.name for h in filesearch.search([docs], "budget plan", content=True)] != ["plan.pdf"]:
            return 9

        # 한글 용량 줄이기: 그림을 다루는 구성 요소(Pillow)가 exe 에 들어갔는지
        import io

        from PIL import Image

        from worknote.shrink import shrink_hwpx

        img = Image.blend(Image.linear_gradient("L").resize((1600, 1000)).convert("RGB"),
                          Image.effect_noise((1600, 1000), 40).convert("RGB"), 0.3)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        with zipfile.ZipFile(docs / "사진.hwpx", "w") as z:
            z.writestr(zipfile.ZipInfo("mimetype"), "application/hwp+zip")
            z.writestr("Contents/content.hpf", '<opf:package xmlns:opf="o"><opf:manifest>'
                       '<opf:item id="i1" href="BinData/i1.png" media-type="image/png"/></opf:manifest></opf:package>')
            z.writestr("Contents/section0.xml", '<s xmlns:hp="p" xmlns:hc="c"><hp:pic><hp:curSz width="14400" height="9000"/>'
                       '<hc:img binaryItemIDRef="i1"/></hp:pic></s>')
            z.writestr(zipfile.ZipInfo("BinData/i1.png"), buf.getvalue())
        shrunk = shrink_hwpx(docs / "사진.hwpx")
        if not shrunk.output or shrunk.after >= shrunk.before / 3:
            return 10
        with zipfile.ZipFile(shrunk.output) as z:
            if "BinData/i1.jpg" not in z.namelist() or Image.open(io.BytesIO(z.read("BinData/i1.jpg"))).size != (400, 250):
                return 11

        # 개인정보 가리기: 마스킹 엔진·엑셀 구성 요소·글자 인식 데이터가 exe 에 들어갔는지 (대장은 임시 폴더에)
        import os

        os.environ["PDF_MASKER_HOME"] = str(tmp / "pdf-masker")
        import openpyxl

        from pdf_masker import ocr
        from worknote import doctools

        if ocr.tessdata_dir() is None:
            return 12
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Tel 010-1234-5678")
            pdf.save(str(docs / "민원.pdf"))
        wb = openpyxl.Workbook()
        wb.active.append(["휴대전화", "010-9876-5432"])
        wb.save(docs / "명단.xlsx")
        from pdf_masker import workers

        pool = workers.new_pool(1)              # 여러 파일을 나눠 가리는 하위 프로세스가 exe 에서도 켜지는지
        try:
            if pool is None or pool.submit(os.getpid).result(timeout=90) == os.getpid():
                return 21
        except Exception:                       # noqa: BLE001
            return 21
        finally:
            if pool is not None:
                workers.terminate(pool)
        jobs = doctools.Jobs()
        job = jobs.start("mask", [str(docs / "민원.pdf"), str(docs / "명단.xlsx")], {})["job"]
        import time

        for _ in range(600):
            if jobs.poll(job)["done"]:
                break
            time.sleep(0.05)
        items = jobs.poll(job)["items"]
        if [i["status"] for i in items] != ["완료", "완료"] or any(i["result"]["total"] != 1 for i in items):
            return 13
        with pymupdf.open(docs / "민원_마스킹.pdf") as pdf:
            if "1234-5678" in pdf[0].get_text():
                return 14
        if openpyxl.load_workbook(docs / "명단_마스킹.xlsx").active["B1"].value == "010-9876-5432":
            return 15
        if doctools.ledger_xlsx()[0] != 2:
            return 16

        # 파일 찾기 미리보기 (PDF 쪽 그림, 한글 문서 글자) 와 업데이트 준비
        from worknote import preview, updates

        mime, png = preview.image(str(docs / "민원.pdf"), 0, 400)
        if mime != "image/png" or not png.startswith(b"\x89PNG") or preview.info(str(docs / "사진.hwpx"))["kind"] != "doc":
            return 17
        if (updates.current_exe() is not None) != bool(getattr(sys, "frozen", False)):
            return 18

        # 회의록 정리: 규칙 정리와, AI 정리 구성 요소(Claude API)가 exe 에 들어갔는지 (인터넷에는 나가지 않음)
        import anthropic

        from worknote import organize

        r = organize.organize_text("결정: 확정\n할 일: 보고 @홍길동 12/24까지")
        if r["decisions"] != ["확정"] or r["actions"][0]["owner"] != "홍길동" or not organize.sdk_ok():
            return 19
        if not callable(anthropic.Anthropic(api_key="selftest-not-a-key").beta.messages.create):     # 늦게 불러오는 모듈까지
            return 19

        # PDF 용량 줄이기, 산출내역서·출장 증빙 엑셀, 영수증 글자 인식
        import warnings

        from worknote import moving, receipts, sheets
        from worknote.shrink_pdf import work as shrink_pdf

        with pymupdf.open() as pdf:
            pdf.new_page(width=300, height=200).insert_image((0, 0, 300, 200), stream=buf.getvalue())
            pdf.save(str(docs / "큰그림.pdf"))
        shrunk = shrink_pdf(str(docs / "큰그림.pdf"), str(docs / "작은그림.pdf"), {}, "")
        if not shrunk.output or shrunk.after >= shrunk.before / 2:
            return 22
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sheet = sheets.receipt_sheet({"rows": [{"date": "2026-01-05", "content": "택시", "kind": "교통비", "amount": 12300}]}, [("영수증", receipts._jpeg(img))])
        if openpyxl.load_workbook(io.BytesIO(sheet)).active["D8"].value != 12300:
            return 23
        cost = sheets.cost_sheet({"name": "점검", "groups": [{"key": "labor", "name": "인건비", "half": True, "rows": [{"name": "연구원", "unit": 1000, "qty": 1, "dur": 1, "pct": 50}]}], "adds": [], "last": True, "vat": True})
        if openpyxl.load_workbook(io.BytesIO(cost)).active["G5"].value != "=ROUNDDOWN(ROUND(C5*D5*E5*F5/50%,4),0)":
            return 23
        with pymupdf.open() as pdf:
            pdf.new_page(width=300, height=120).insert_text((20, 60), "TOTAL 12,300", fontsize=28)
            if "12,300" not in receipts.read_picture(pdf[0].get_pixmap(dpi=150).tobytes("png")):
                return 23

        if not isinstance(moving.open_folders()["folders"], list):          # 열려 있는 탐색기 창 찾기
            return 23

        # 서식 보관함: 서식 파일과 미리보기 그림이 exe 에 들어갔고, 사본이 만들어지는지
        from worknote import forms

        for f in forms.catalog():
            if not f["previews"] or not all(forms.preview(f["file"], i).startswith(b"\x89PNG") for i in range(len(f["previews"]))):
                return 20
            if not zipfile.is_zipfile(forms.make_copy(f["file"], tmp / "서식")):
                return 20

        # PDF 합치기와 회의록 한글 문서: 구성 요소와 서식이 exe 에 들어갔는지
        import pymupdf

        from worknote import bindpdf, minutes

        with pymupdf.open() as doc:
            doc.new_page()
            doc.save(os.path.join(tmp, "one.pdf"))
        Image.new("RGB", (60, 40), "red").save(os.path.join(tmp, "two.png"))
        joined = bindpdf.join([{"path": os.path.join(tmp, n)} for n in ("one.pdf", "two.png")], os.path.join(tmp, "both.pdf"), os.path.join(tmp, "log"))
        meeting = dict.fromkeys(("title", "date", "place", "attendees", "agenda", "content", "decisions"), "시험")
        if joined["pages"] != 2 or not minutes.make(meeting, []).startswith(b"PK"):
            return 25

        # 사진을 스캔본으로: 그림 셈(Pillow 의 ImageMath)이 exe 에 들어갔는지
        from PIL import ImageDraw

        from worknote import photoscan

        shot = Image.new("RGB", (600, 800), (90, 60, 40))
        ImageDraw.Draw(shot).polygon([(90, 80), (500, 110), (520, 700), (70, 680)], fill=(200, 190, 170))
        shot.save(os.path.join(tmp, "shot.jpg"))
        os.mkdir(os.path.join(tmp, "scan"))
        made = photoscan.work(os.path.join(tmp, "shot.jpg"), {"mode": "gray"}, os.path.join(tmp, "scan"))
        if made["cropped"] != 1 or photoscan.bind(made["files"], os.path.join(tmp, "scan.pdf")) != 1:
            return 26

        # PDF 편집: 한글을 넣고 다시 읽을 수 있는지
        from worknote import editpdf

        editpdf.save(os.path.join(tmp, "one.pdf"), "", [{"from": 0, "turn": 90, "items": [{"type": "text", "t": 90, "x": 0.1, "y": 0.1, "size": 14, "text": "한글 편집"}]}], {}, os.path.join(tmp, "edited.pdf"))
        with pymupdf.open(os.path.join(tmp, "edited.pdf")) as doc:
            if "한글 편집" not in doc[0].get_text() or doc[0].rotation != 90:
                return 27

        # 이미지 편집: 펴고 돌리고 밝게 한 그림을 저장하는지
        from worknote import imageedit

        steps = [{"op": "flat", "corners": [[0.15, 0.1], [0.83, 0.14], [0.86, 0.87], [0.12, 0.85]]}, {"op": "turn", "angle": 90}, {"op": "tone", "light": 20, "sharp": 20}, {"op": "scan", "mode": "gray"}]
        made = imageedit.save(os.path.join(tmp, "shot.jpg"), steps, {}, "jpg", 300, tmp)
        if made["width"] != 300 or made["height"] >= 300:
            return 28

        # 화면 파일(웹·글꼴)이 exe 에 들어갔고, 서버를 거쳐 읽고 쓸 수 있는지
        import json
        import threading
        import urllib.request

        from worknote.server import make_server

        server, api = make_server(store)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def post(name, body):
            request = urllib.request.Request(f"{base}/api/{name}", data=json.dumps(body).encode(), headers={"X-Token": api.token})
            with urllib.request.urlopen(request, timeout=10) as r:
                return json.loads(r.read())

        try:
            with urllib.request.urlopen(f"{base}/?t={api.token}", timeout=10) as r:
                page = r.read().decode("utf-8")
            for name in ("app.js", "office.js", "officepage.js", "costpage.js", "receiptpage.js", "renames.js", "explorer.js", "repeat.js", "calendar.js", "weekly.js", "bindpage.js", "photopage.js", "editpage.js", "imagepage.js", "duplicatespage.js", "dockpage.js", "app.css", "fonts/PretendardVariable.woff2", "fonts/NanumPenScript.woff2"):
                with urllib.request.urlopen(f"{base}/{name}", timeout=10) as r:
                    if len(r.read()) < 1000:
                        return 6
            post("add", {"table": "notes", "values": {"title": "시험"}})
            boot = post("boot", {})
        finally:
            server.shutdown()
            server.server_close()
        ok = "서무비서" in page and [n["title"] for n in boot["notes"]] == ["시험"] and len(boot["contacts"]) == 1
        store.close()
        if not ok:
            return 7
    return 0


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()            # 여러 파일을 나눠 가리는 하위 프로세스면 여기서 일을 하고 끝난다
    if restart_clean():
        sys.exit(0)
    if "--selftest-old-update" in sys.argv:
        sys.exit(play_old())
    if "--selftest-update" in sys.argv:
        from pathlib import Path

        from worknote.updates import launch

        launch(Path(sys.executable))
        sys.exit(0)
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--remind" in sys.argv:                  # 기한 알림만 띄우고 끝난다
        from worknote.remind import run as remind

        remind()
        sys.exit(0)
    from worknote.app import run

    sys.exit(run())
