# SPDX-License-Identifier: AGPL-3.0-or-later
"""업무수첩을 exe 로 묶을 때의 시작점. 더블클릭하면 창이 열린다."""

import sys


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
            for name in ("app.js", "app.css", "fonts/PretendardVariable.woff2"):
                with urllib.request.urlopen(f"{base}/{name}", timeout=10) as r:
                    if len(r.read()) < 1000:
                        return 6
            post("add", {"table": "notes", "values": {"title": "시험"}})
            boot = post("boot", {})
        finally:
            server.shutdown()
            server.server_close()
        ok = "업무수첩" in page and [n["title"] for n in boot["notes"]] == ["시험"] and len(boot["contacts"]) == 1
        store.close()
        if not ok:
            return 7
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    from worknote.app import run

    sys.exit(run())
