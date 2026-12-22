# SPDX-License-Identifier: AGPL-3.0-or-later
"""출장 증빙·산출내역서의 엑셀과 영수증 읽기, 파일 지우기 통로. 영수증과 이름은 모두 지어낸 것이다."""

import base64
import io
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

openpyxl = pytest.importorskip("openpyxl")
Image = pytest.importorskip("PIL.Image")
pymupdf = pytest.importorskip("pymupdf")

from worknote import receipts, sheets, tolls
from worknote.server import make_server
from worknote.store import Store


def _png(size=(300, 200), color="white"):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _pdf(*lines):
    with pymupdf.open() as doc:
        page = doc.new_page(width=400, height=300)
        for i, line in enumerate(lines):
            page.insert_text((30, 40 + i * 24), line, fontname="korea", fontsize=12)
        return doc.tobytes()


COST = {"title": "=1+1", "name": "학술연구용역", "cut": 1000, "vat": True, "basis": "근거",
        "groups": [{"key": "labor", "name": "인건비", "heads": ["월 단가(원)", "인원", "개월", "참여율(%)"], "rows": [{"name": "=HYPERLINK(1)", "unit": 3000000, "qty": 1, "dur": 6, "pct": 50, "note": ""}]},
                   {"key": "cost", "name": "경비", "heads": ["단가(원)", "수량", "횟수", "비율(%)"], "rows": []}],
        "adds": [{"key": "admin", "name": "일반관리비", "rate": 6, "base": ["labor", "cost"], "why": "x"}, {"key": "profit", "name": "이윤", "rate": 10, "base": ["labor", "cost", "admin"], "why": "x"}]}


def _cells(data):
    return {c.value: c for row in openpyxl.load_workbook(io.BytesIO(data)).active.iter_rows() for c in row if c.value is not None}


def test_cost_sheet_has_formulas_and_keeps_typed_text_as_text():
    cells = _cells(sheets.cost_sheet(COST))
    assert "=ROUNDDOWN(ROUND(C5*D5*E5*F5,4),0)" in cells
    half = {**COST, "groups": [{**COST["groups"][0], "half": True}, COST["groups"][1]]}
    assert "=ROUNDDOWN(ROUND(C5*D5*E5*F5/50%,4),0)" in _cells(sheets.cost_sheet(half))
    assert cells["=1+1 산출내역서"].data_type == "s" and cells["  =HYPERLINK(1)"].data_type == "s"        # 적은 글이 수식으로 돌지 않는다
    with pytest.raises(ValueError):
        sheets.cost_sheet({**COST, "cut": 7})


def test_receipt_sheet():
    rows = [{"date": "2026-10-21", "content": "=2+2", "kind": "교통비", "amount": 23700, "check": True}, {"date": "", "content": "숙박", "kind": "숙박비", "amount": 82500}]
    book = openpyxl.load_workbook(io.BytesIO(sheets.receipt_sheet({"rows": rows, "user": "홍길동"}, [("a.jpg", receipts._photo(_png())), ("b", receipts._photo(_png((200, 900)))), ("c", receipts._photo(_png()))])))
    ws = book.active
    values = [c.value for row in ws.iter_rows() for c in row]
    assert 23700 in values and 82500 in values and len(ws._images) == 3
    assert next(c for row in ws.iter_rows() for c in row if c.value == "=2+2").data_type == "s"
    with pytest.raises(ValueError):
        sheets.receipt_sheet({"rows": []}, [])


def test_pictures_and_pdfs():
    r = receipts.Reader()
    for name, data in (("a.txt", b"x"), ("a.jpg", b"not a picture"), ("a.pdf", b"%PDF-broken")):
        with pytest.raises(receipts.ReceiptError):
            r.add(name, data)
    got = r.add("영수증.pdf", _pdf("코레일 승차권", "승차일 2026.10.21", "영수금액 21,330원"))
    f = r.state()[0]
    assert got["ids"] == [f["id"]] and f["state"] == "done" and "영수금액 21,330원" in f["text"].splitlines()      # 글자가 있는 PDF 는 바로
    assert r.picture(f["id"])[:2] == b"\xff\xd8" and r.pictures([f["id"], "없음"])[0][0] == "영수증.pdf"
    r.drop(f["id"])
    assert r.state() == [] and not r.busy()
    with pytest.raises(receipts.ReceiptError):
        for _ in range(3):
            with pymupdf.open() as doc:
                for _ in range(9):
                    doc.new_page().insert_text((50, 50), "receipt text page " * 3)
                r.add("많음.pdf", doc.tobytes())
    r.close()


def test_reads_a_photo_in_its_own_process():
    with pymupdf.open() as doc:
        doc.new_page(width=300, height=160).insert_text((20, 60), "TOTAL 12,300", fontsize=28)
        photo = doc[0].get_pixmap(dpi=150).tobytes("png")
    r = receipts.Reader()
    r.add("붙여넣은 사진", photo)
    end = time.time() + 90
    while r.busy() and time.time() < end:
        time.sleep(0.05)
    f = r.state()[0]
    assert (f["state"], f["error"]) == ("done", "") and "12,300" in f["text"]
    r.close()


def _toll_picture(*slips):
    """점 글꼴 숫자를 그대로 찍은 하이패스 영수증 모양: 칸마다 (일시, 공급가액, 부가세)."""
    img = Image.new("L", (1 + 219 * len(slips), 310), 255)

    def stamp(x, y, text, shapes):
        for ch in text:
            if ch in shapes:
                for j, line in enumerate(shapes[ch].split()):
                    for i, dot in enumerate(line):
                        if dot == "#":
                            img.putpixel((x + i, y + j), 0)
            x += {" ": 14, ",": 2}.get(ch, 5)

    for n in range(len(slips) + 1):
        img.paste(0, (219 * n, 0, 219 * n + 1, 310))
    for n, (when, supply, vat) in enumerate(slips):
        x = 219 * n + 40
        for k in range(12):
            img.paste(0, (x, 10 + k * 8, x + 60, 12 + k * 8))
        stamp(x, 120, when, tolls._DIGITS)
        stamp(x, 180, supply, tolls._SMALL)
        stamp(x + 100, 180, vat, tolls._SMALL)
    return img


def test_reads_toll_slips_dot_by_dot(monkeypatch):
    img = _toll_picture(("2026 10 21 17 46", "4,100", "0"), ("2026 10 21 13 35", "909", "91"), ("2026 13 40 13 35", "1,900", "12"))
    parts = tolls.cells(img)
    assert len(parts) == 3 and all(tolls.crisp(p) for p in parts)
    assert [tolls.facts(p) for p in parts] == [("2026년 10월 21일 17:46", 4100), ("2026년 10월 21일 13:35", 1000), ("", 0)]      # 없는 날짜와 안 맞는 부가세는 내놓지 않는다
    assert tolls.cells(Image.new("L", (800, 600), 255)) != [] and len(tolls.cells(Image.new("L", (800, 600), 255))) == 1
    # 글자 인식이 틀린 날짜와 금액은 점으로 읽은 값에 밀리고, 이름은 많이 나온 것을 쓴다
    said = iter(["하미패스는\n한국도로공사 가가영업소\n입구영업소: aS\n2028년12월08일\n1종 47,100원(카드)", "하이패스는\n한국도로공사 가가명업소\n입 구영업소 : 나나", "한국도로공사 다다영업소\n입구영업소: 나나"])
    text = tolls.read(parts[0], lambda _: next(said))
    assert text.splitlines()[:5] == ["하이패스 통행료 영수증", "입구영업소: 나나", "출구영업소: 가가", "통행일시 2026년 10월 21일 17:46", "영수금액 4,100원"]
    assert "2028" not in text and "47,100" not in text
    # 점으로 못 읽는 금액은 두 번 넘게 같게 읽혔을 때만
    assert tolls.money("1종 2,800원(카드)\n공급가액: 2,800 원 부가세:0원") == [2800, 2800] and tolls.money("1종 5원(카드)") == []


def test_unread_digit_never_becomes_a_smaller_amount():
    img = _toll_picture(("2026 10 21 17 46", "4,100", "0"))
    img.paste(0, (40 - 5, 180, 40, 188))                    # 앞에 못 읽는 숫자가 붙어 있다
    assert tolls.facts(img)[1] == 0


def test_table_files():
    want = "이용일\t금액\n2026-10-21\t8200"
    book = openpyxl.Workbook()
    book.active.append(["이용일", "금액"])
    import datetime
    book.active.append([datetime.datetime(2026, 10, 21), 8200.0])
    buf = io.BytesIO()
    book.save(buf)
    assert receipts.table_text("a.xlsx", buf.getvalue()) == want
    assert receipts.table_text("a.csv", "이용일,금액\n2026-10-21,8200\n".encode("cp949")) == want
    assert receipts.table_text("a.xls", "<html><TABLE><tr><th>이용일<th>금액</tr><tr><td>2026-10-21</td><td>8200</td></tr></TABLE>".encode()) == want
    with pytest.raises(receipts.ReceiptError):
        receipts.table_text("a.xls", b"\xd0\xcf\x11\xe0rest")


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    store = Store(tmp_path / "home" / "w.db")
    store.set_setting("form_folder", str(tmp_path / "out"))
    server, api = make_server(store, token="test-token-not-a-secret")
    opened = []
    api.opener = opened.append
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(name, body=None):
        request = urllib.request.Request(f"{base}/api/{name}", data=json.dumps(body or {}).encode(), headers={"X-Token": api.token})
        try:
            with urllib.request.urlopen(request, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    call.base, call.api, call.opened, call.store = base, api, opened, store
    yield call
    server.shutdown()
    server.server_close()
    api.receipts.close()
    store.close()


def test_sheets_and_receipts_over_http(web):
    status, r = web("cost_xlsx", COST)
    assert status == 200 and r["opened"] and web.opened == [r["path"]] and openpyxl.load_workbook(r["path"])
    assert web("cost_xlsx", {**COST, "adds": [{}]})[0] == 400
    assert web("receipt_add", {"name": "a.jpg", "data": "%%"})[0] == 400
    status, r = web("receipt_add", {"name": "a.pdf", "data": base64.b64encode(_pdf("택시 영수증 승차 2026.10.22", "요금 12,300원 합계 12,300원")).decode()})
    key = r["ids"][0]
    assert status == 200 and web("receipt_poll")[1]["files"][0]["id"] == key
    with urllib.request.urlopen(f"{web.base}/receipt?t={web.api.token}&id={key}", timeout=10) as p:
        assert p.headers["Content-Type"] == "image/jpeg"
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(f"{web.base}/receipt?t=wrong&id={key}", timeout=10)
    status, r = web("receipt_xlsx", {"rows": [{"date": "2026-10-22", "content": "택시", "kind": "교통비", "amount": 12300}], "files": [key], "label": "2026-10-22"})
    assert status == 200 and len(openpyxl.load_workbook(r["path"]).active._images) == 1
    assert web("receipt_drop")[0] == 200 and web("receipt_poll")[1]["files"] == []


def test_trash_moves_only_what_was_asked(web, tmp_path):
    gone = []
    web.api.dupes.trash = gone.append
    f = tmp_path / "지울 파일.txt"
    f.write_text("x")
    assert web("trash", {"path": str(f)})[0] == 200 and gone == [str(f)] and str(f) in web.api.index.gone
    for bad in (str(tmp_path), str(tmp_path / "없음.txt"), str(web.store.path)):             # 폴더, 없는 파일, 서무비서의 자료
        assert web("trash", {"path": bad})[0] == 400
    assert gone == [str(f)]

    def refuse(path):
        raise OSError(5, "휴지통으로 옮길 수 없는 드라이브입니다")
    web.api.dupes.trash = refuse
    status, r = web("trash", {"path": str(f)})
    assert status == 400 and "휴지통" in r["error"]
