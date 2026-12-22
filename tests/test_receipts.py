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

from worknote import receipts, sheets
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
    assert "=ROUNDDOWN(ROUND(B9*C9*D9*E9/100,4),0)" in cells or any(str(v).startswith("=ROUNDDOWN(ROUND(B") for v in cells)
    assert cells["=1+1"].data_type == "s" and cells["=HYPERLINK(1)"].data_type == "s"        # 적은 글이 수식으로 돌지 않는다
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
