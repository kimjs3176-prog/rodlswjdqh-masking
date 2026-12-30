"""서무비서(worknote)의 저장·찾기 시험. 창은 띄우지 않는다."""

import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

import pytest

from worknote import filesearch
from worknote.store import Store, chosung, format_phone


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


def test_notes_are_listed_pinned_first(store):
    a = store.add("notes", title="첫 메모", body="내용")
    b = store.add("notes", title="둘째", pinned=1)
    assert [r["id"] for r in store.all("notes")] == [b, a]
    store.update("notes", a, body="고친 내용")
    assert store.get("notes", a)["body"] == "고친 내용"
    store.delete("notes", b)
    assert [r["id"] for r in store.all("notes")] == [a]


def test_unknown_column_is_rejected(store):
    with pytest.raises(KeyError):
        store.add("notes", nope="x")


def test_data_survives_reopen(tmp_path):
    s = Store(tmp_path / "t.db")
    s.add("notes", title="남아야 함")
    s.close()
    s = Store(tmp_path / "t.db")
    assert [r["title"] for r in s.all("notes")] == ["남아야 함"]
    s.close()


def test_contact_search(store):
    hong = store.add("contacts", name="홍길동", org="한국상사", dept="총무팀", mobile="010-1234-5678", email="hong@example.com")
    kim = store.add("contacts", name="김영희", org="대한물산", phone="02-345-6789")
    find = lambda q: [r["id"] for r in store.all("contacts", q)]   # noqa: E731
    assert find("길동") == [hong]
    assert find("ㅎㄱㄷ") == [hong]              # 첫소리
    assert find("ㄱㅇㅎ") == [kim]
    assert find("12345678") == [hong]            # 줄표 없이 적은 전화번호
    assert find("023456789") == [kim]
    assert find("HONG@") == [hong]               # 대소문자 구분 없음
    assert find("한국 총무") == [hong]           # 낱말이 모두 들어 있어야
    assert find("한국 대한") == []
    assert find("") == [kim, hong]               # 가나다순


def test_favorites_come_first(store):
    store.add("contacts", name="가나다")
    star = store.add("contacts", name="하하하", favorite=1)
    assert store.all("contacts")[0]["id"] == star


def test_chosung():
    assert chosung("홍길동 Kim") == "ㅎㄱㄷ Kim"


@pytest.mark.parametrize("raw, expected", [
    ("01012345678", "010-1234-5678"), ("0111234567", "011-123-4567"), ("021234567", "02-123-4567"),
    ("0212345678", "02-1234-5678"), ("0639191234", "063-919-1234"), ("07012345678", "070-1234-5678"),
    ("15881234", "1588-1234"), ("010 1234 5678", "010-1234-5678"), ("010-1234-5678", "010-1234-5678"),
    ("내선 123", "내선 123"), ("+82-10-1234-5678", "+82-10-1234-5678"), ("1234", "1234"), ("", ""),
])
def test_format_phone(raw, expected):
    assert format_phone(raw) == expected


def test_contacts_csv_round_trip(store, tmp_path):
    store.add("contacts", name="홍길동", org="한국상사", mobile="010-1234-5678", memo="첫 줄\n둘째 줄, 쉼표")
    path = tmp_path / "c.csv"
    assert store.export_contacts(path) == 1
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")        # 엑셀이 한글을 알아보도록
    other = Store(tmp_path / "other.db")
    assert other.import_contacts(path) == (1, 0)
    assert other.import_contacts(path) == (0, 1)                # 같은 사람을 두 번 넣지 않는다
    got = other.all("contacts")[0]
    assert (got["name"], got["org"], got["memo"]) == ("홍길동", "한국상사", "첫 줄\n둘째 줄, 쉼표")
    other.close()


def test_import_accepts_excel_cp949_and_other_headers(store, tmp_path):
    path = tmp_path / "in.csv"
    path.write_bytes("성명,회사,핸드폰,메일,모르는 열\r\n김영희,대한물산,01098765432,kim@example.com,x\r\n,빈 이름,,,\r\n".encode("cp949"))
    assert store.import_contacts(path) == (1, 0)
    got = store.all("contacts")[0]
    assert (got["name"], got["org"], got["mobile"], got["email"]) == ("김영희", "대한물산", "010-9876-5432", "kim@example.com")


def test_import_without_name_column_fails(store, tmp_path):
    path = tmp_path / "in.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        store.import_contacts(path)


def test_meeting_text_and_actions(store):
    mid = store.add("meetings", title="주간 회의", date="2026-01-05 10:00", attendees="홍길동, 김영희", content="일정 점검")
    a = store.add("actions", meeting_id=mid, task="자료 보내기", owner="홍길동", due="1/9")
    store.add("actions", meeting_id=mid, task="회의실 예약", done=1)
    assert store.open_action_count(mid) == 1
    text = store.meeting_text(mid)
    assert "[회의록] 주간 회의" in text and "■ 참석자: 홍길동, 김영희" in text
    assert "[ ] 자료 보내기 (홍길동, 1/9까지)" in text and "[완료] 회의실 예약" in text
    assert "장소" not in text and "결정 사항" not in text           # 비어 있는 칸은 적지 않는다
    store.delete("meetings", mid)
    assert store.get("actions", a) is None                           # 회의록을 지우면 할 일도 지운다


def test_purge_empty_keeps_written_records(store):
    store.add("notes")
    keep = store.add("notes", body="내용")
    store.add("contacts")
    store.add("meetings", date="2026-01-05")
    with_todo = store.add("meetings", date="2026-01-05")
    store.add("actions", meeting_id=with_todo, task="할 일")
    store.purge_empty()
    assert [r["id"] for r in store.all("notes")] == [keep]
    assert store.all("contacts") == []
    assert [r["id"] for r in store.all("meetings")] == [with_todo]


def test_settings_and_backup(store, tmp_path):
    assert store.get_setting("k", "기본") == "기본"
    store.set_setting("k", "값")
    store.set_setting("k", "새 값")
    assert store.get_setting("k") == "새 값"
    store.add("notes", title="백업할 메모")
    store.backup(tmp_path / "b.db")
    copy = Store(tmp_path / "b.db")
    assert [r["title"] for r in copy.all("notes")] == ["백업할 메모"]
    copy.close()


# ---------------------------------------------------------------- 파일 찾기

@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "문서"
    (root / "2026" / "출장").mkdir(parents=True)
    (root / ".숨김").mkdir()
    (root / "node_modules").mkdir()
    (root / "출장 보고서.txt").write_text("예산 집행 내역", encoding="utf-8")
    (root / "2026" / "회의 안건.hwp").write_bytes(b"\x00binary")
    (root / "2026" / "출장" / "출장 계획.docx").write_bytes(b"")
    (root / "2026" / "예산.csv").write_bytes("항목,금액\r\n출장비,1000\r\n".encode("cp949"))
    (root / ".숨김" / "출장 비밀.txt").write_text("x", encoding="utf-8")
    (root / "node_modules" / "출장.txt").write_text("x", encoding="utf-8")
    (root / "~$출장 임시.docx").write_bytes(b"")
    with zipfile.ZipFile(root / "2026" / "계획.docx", "w") as z:
        z.writestr("word/document.xml", "<w:p><w:r><w:t>예산 &amp; </w:t></w:r><w:r><w:t>집행 계획</w:t></w:r></w:p>")
    return root


def names(hits):
    return sorted(h.name for h in hits)


def test_search_by_name(docs):
    assert names(filesearch.search([docs], "출장")) == ["출장 계획.docx", "출장 보고서.txt"]
    assert names(filesearch.search([docs], "출장 보고")) == ["출장 보고서.txt"]
    assert names(filesearch.search([docs], "*.HWP")) == ["회의 안건.hwp"]
    assert names(filesearch.search([docs], "출장*")) == ["출장 계획.docx", "출장 보고서.txt"]
    assert names(filesearch.search([docs], "없는말")) == []


def test_search_options(docs):
    assert names(filesearch.search([docs], "출장", recursive=False)) == ["출장 보고서.txt"]
    assert "출장 비밀.txt" in names(filesearch.search([docs], "출장", hidden=True))
    assert names(filesearch.search([docs], exts=(".hwp", ".csv"))) == ["예산.csv", "회의 안건.hwp"]
    old = docs / "출장 보고서.txt"
    os.utime(old, (time.time() - 90 * 86400,) * 2)
    assert names(filesearch.search([docs], "출장", since=time.time() - 86400)) == ["출장 계획.docx"]


def test_search_in_content(docs):
    hits = list(filesearch.search([docs], "예산 집행", content=True))
    assert names(hits) == ["계획.docx", "출장 보고서.txt"]
    assert {h.where for h in hits} == {"내용"}
    assert names(filesearch.search([docs], "예산 & 집행", content=True)) == ["계획.docx"]      # &amp; 를 풀어서 견준다
    assert names(filesearch.search([docs], "출장비", content=True)) == ["예산.csv"]             # 엑셀이 저장한 cp949
    assert names(filesearch.search([docs], "예산 집행")) == []                                  # 꺼 두면 이름만


def test_initials_exclusion_and_wildcards(docs):
    assert names(filesearch.search([docs], "ㅊㅈㅂㄱㅅ")) == ["출장 보고서.txt"]              # 첫소리 (띄어쓰기 무시)
    assert names(filesearch.search([docs], "출장 -계획")) == ["출장 보고서.txt"]              # 빼는 말
    assert names(filesearch.search([docs], "-출장 *.docx")) == ["계획.docx"]
    assert names(filesearch.search([docs], "예산 -계획", content=True)) == ["예산.csv", "출장 보고서.txt"]   # 내용으로 찾아도 이름 조건은 지킨다
    assert names(filesearch.search([docs], "집행 *.txt", content=True)) == ["출장 보고서.txt"]


def test_content_hit_has_snippet(docs):
    (docs / "긴 글.txt").write_text("머리말 " * 40 + "지체상금은 계약 금액의 일부로 한다 " + "맺음말 " * 40, encoding="utf-8")
    hit = next(iter(filesearch.search([docs], "지체상금", content=True)))
    assert hit.where == "내용" and "지체상금은 계약 금액" in hit.snippet and hit.snippet.startswith("…") and len(hit.snippet) < 130
    assert next(iter(filesearch.search([docs], "출장 보고"))).snippet == ""


def test_index_finds_instantly(docs):
    index = filesearch.Index()
    index.ensure([docs])
    index.wait()
    assert not index.building and index.find("\0")["indexed"] == 5
    found = index.find("출장")
    assert sorted(h["name"] for h in found["hits"]) == ["출장 계획.docx", "출장 보고서.txt"] and found["total"] == 2
    assert found["counts"] == {"": 2, "문서 (한글·워드·PDF·글)": 2}
    assert found["hits"][0]["path"].endswith(found["hits"][0]["name"]) and os.path.exists(found["hits"][0]["path"])
    assert [h["name"] for h in index.find("ㅎㅇ")["hits"]] == ["회의 안건.hwp"]
    assert [h["name"] for h in index.find("", exts=(".csv",))["hits"]] == ["예산.csv"]
    assert [h["name"] for h in index.find("", sort="name", limit=2)["hits"]] == ["계획.docx", "예산.csv"]
    assert index.find("", sort="name", limit=2)["total"] == 5
    assert [h["name"] for h in index.find("", sort="size")["hits"]][0] == "계획.docx"
    old = docs / "출장 보고서.txt"
    os.utime(old, (time.time() - 90 * 86400,) * 2)
    index.ensure([docs], refresh=True)
    index.wait()
    assert [h["name"] for h in index.find("출장", since=time.time() - 86400)["hits"]] == ["출장 계획.docx"]


def test_index_follows_new_files_and_folders(docs, tmp_path):
    index = filesearch.Index()
    index.ensure([docs])
    index.wait()
    (docs / "새 출장 일정.txt").write_text("x", encoding="utf-8")
    index.ensure([docs])                        # 방금 만든 색인은 그대로 쓴다
    index.wait()
    assert index.find("일정")["total"] == 0
    index.ensure([docs], refresh=True)          # 새로 고치면 보인다
    index.wait()
    assert index.find("일정")["total"] == 1
    other = tmp_path / "다른 곳"
    other.mkdir()
    (other / "일정표.xlsx").write_bytes(b"")
    index.ensure([other])                       # 찾을 곳이 바뀌면 새로 만든다
    index.wait()
    assert [h["name"] for h in index.find("일정")["hits"]] == ["일정표.xlsx"]


def test_overlapping_folders_are_searched_once(docs):
    assert names(filesearch.search([docs, docs / "2026", docs], "출장")) == ["출장 계획.docx", "출장 보고서.txt"]


def test_skipped_folder_is_searched_when_chosen(docs):
    assert names(filesearch.search([docs / "node_modules"], "출장")) == ["출장.txt"]


def test_stop_and_progress(docs):
    progress = filesearch.Progress()
    assert len(list(filesearch.search([docs], "", progress=progress))) == progress.scanned == 5
    stopped = filesearch.Progress(stop=threading.Event())
    stopped.stop.set()
    assert list(filesearch.search([docs], "", progress=stopped)) == []


def test_missing_folder_and_broken_file(docs, tmp_path):
    (docs / "깨진.xlsx").write_bytes(b"not a zip")
    assert names(filesearch.search([tmp_path / "없는 폴더", docs], "예산 집행", content=True)) == ["계획.docx", "출장 보고서.txt"]


def test_human_size():
    assert [filesearch.human_size(n) for n in (0, 512, 2048, 5 * 1024 ** 2, 3 * 1024 ** 3)] == [
        "0 B", "512 B", "2.0 KB", "5.0 MB", "3.0 GB"]


# ---------------------------------------------------------------- 화면과 잇는 서버

import json
import threading as _threading
import urllib.error
import urllib.request

from worknote.server import make_server


@pytest.fixture
def web(store):
    server, api = make_server(store, token="test-token-not-a-secret")
    opened = []
    api.opener = api.revealer = opened.append
    _threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def call(name, body=None, token=api.token, headers=None, raw=None):
        data = raw if raw is not None else json.dumps(body or {}).encode()
        request = urllib.request.Request(f"{base}/api/{name}", data=data, headers={"X-Token": token, **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    call.base, call.api, call.opened = base, api, opened
    yield call
    server.shutdown()
    server.server_close()


def get(url, timeout=5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_page_needs_the_token(web):
    assert get(web.base + "/")[0] == 403
    assert get(web.base + "/?t=wrong")[0] == 403
    status, body, headers = get(f"{web.base}/?t={web.api.token}")
    assert status == 200 and web.api.token.encode() in body and "default-src 'self'" in headers["Content-Security-Policy"]
    assert get(web.base + "/app.js")[0] == 200 and get(web.base + "/fonts/PretendardVariable.woff2")[0] == 200
    assert get(web.base + "/../store.py")[0] == 404 and get(web.base + "/%2e%2e/store.py")[0] == 404


def test_api_rejects_strangers(web):
    assert web("boot", token="wrong")[0] == 403
    assert web("boot", headers={"Origin": "https://evil.example"})[0] == 403        # 다른 사이트가 부르는 요청
    assert web("boot", headers={"Host": "evil.example"})[0] == 403                  # 주소를 속여 들어오는 요청
    assert web("boot")[0] == 200
    assert web("nope")[0] == 404 and web("_table")[0] == 404 and web("store")[0] == 404


@pytest.mark.parametrize("path, size, code", [("boot", 300_000, b" 403 "), ("add", 21 * 1024 * 1024, b" 413 ")])
def test_refusal_reaches_a_client_that_is_still_sending(web, path, size, code):
    """본문을 읽지 않고 연결을 끊으면 거절하는 답까지 함께 사라질 수 있다 (Windows 에서 WinError 10053)."""
    import socket

    host, port = web.base.removeprefix("http://").split(":")
    token = "wrong" if code == b" 403 " else web.api.token
    with socket.create_connection((host, int(port)), timeout=10) as s:
        s.sendall(f"POST /api/{path} HTTP/1.1\r\nHost: {host}:{port}\r\nX-Token: {token}\r\nContent-Length: {size}\r\n\r\n".encode())
        time.sleep(0.3)                         # 서버는 벌써 거절했다
        for _ in range(size // 100_000):
            s.sendall(b"x" * 100_000)
        time.sleep(0.2)
        assert code in s.recv(200)


def test_api_edits_records(web, store):
    status, note = web("add", {"table": "notes", "values": {"title": "서버로 만든 메모"}})
    assert status == 200 and note["id"] and note["title"] == "서버로 만든 메모"
    assert web("update", {"table": "notes", "id": note["id"], "values": {"body": "고침", "pinned": 1}})[1]["body"] == "고침"
    assert web("add", {"table": "contacts", "values": {"name": "홍길동", "mobile": "01012345678"}})[1]["mobile"] == "010-1234-5678"
    boot = web("boot")[1]
    assert [n["title"] for n in boot["notes"]] == ["서버로 만든 메모"] and boot["file_types"]["엑셀"] and boot["settings"]["file_folders"]
    assert web("add", {"table": "settings", "values": {}})[0] == 400
    assert web("add", {"table": "notes", "values": {"id": 9}})[0] == 400
    assert web("update", {"table": "notes", "id": 999, "values": {"body": "x"}})[0] == 400
    assert web("delete", {"table": "notes", "id": note["id"]})[0] == 200 and store.all("notes") == []
    web("setting", {"key": "theme", "value": "dark"})
    assert web("boot")[1]["settings"]["theme"] == "dark"


def test_api_contacts_csv(web, store):
    csv_bytes = "이름,휴대전화\r\n김영희,01098765432\r\n".encode("cp949")
    status, result = web("import_contacts", raw=csv_bytes)
    assert status == 200 and (result["added"], result["skipped"]) == (1, 0) and result["contacts"][0]["mobile"] == "010-9876-5432"
    assert web("import_contacts", raw=b"a,b\n1,2\n")[0] == 400
    status, body, headers = get(f"{web.base}/download/contacts.csv?t={web.api.token}")
    assert status == 200 and "김영희" in body.decode("utf-8-sig") and "attachment" in headers["Content-Disposition"]
    assert get(web.base + "/download/contacts.csv")[0] == 403
    status, body, _ = get(f"{web.base}/download/backup.db?t={web.api.token}")
    assert status == 200 and body.startswith(b"SQLite format 3")


def test_api_file_search_and_open(web, docs):
    assert web("search", {"folders": [str(docs / "없는 폴더")], "text": "출장"})[0] == 400
    job = web("search", {"folders": [str(docs)], "text": "예산 집행", "content": True})[1]["job"]
    for _ in range(100):
        result = web("poll", {"job": job, "from": 0})[1]
        if result["done"]:
            break
        time.sleep(0.05)
    assert sorted(h["name"] for h in result["hits"]) == ["계획.docx", "출장 보고서.txt"] and result["scanned"] == 5
    assert web("poll", {"job": "다른 것", "from": 0})[1]["stale"] is True
    path = result["hits"][0]["path"]
    assert web("open", {"path": path})[0] == 200 and web("reveal", {"path": path})[0] == 200 and web.opened == [path, path]
    assert web("open", {"path": str(docs / "없는 파일.txt")})[0] == 400

    assert web("find", {"folders": [], "text": "출장"})[0] == 400
    for _ in range(100):
        found = web("find", {"folders": [str(docs)], "text": "출장", "sort": "name"})[1]
        if not found["building"]:
            break
        time.sleep(0.05)
    assert [h["name"] for h in found["hits"]] == ["출장 계획.docx", "출장 보고서.txt"] and found["indexed"] == 5

    listing = web("dirs", {"path": str(docs)})[1]
    assert [d["name"] for d in listing["dirs"]] == ["2026", "node_modules"] and listing["parent"] == str(docs.parent)
    assert web("dirs", {"path": ""})[1]["dirs"] and web("dirs", {"path": str(docs / "없음")})[0] == 400


def test_window_alive_signals(web):
    assert web.api.bye_at is None
    get_status = urllib.request.urlopen(urllib.request.Request(f"{web.base}/api/bye?t={web.api.token}", data=b"{}"), timeout=5).status
    assert get_status == 200 and web.api.bye_at is not None
    web("ping")
    assert web.api.bye_at is None


# ---------------------------------------------------------------- PDF·옛 한글(.hwp) 내용

import struct
import zlib

from worknote.hwp import Cfb, hwp_text

FREE, END, FATSECT = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD


def make_cfb(streams: dict) -> bytes:
    """시험용 복합 파일(.hwp 의 겉 형식)을 만든다. 길은 '이름' 또는 '폴더/이름' (폴더는 한 겹만)."""
    def pad(data, size):
        return data + b"\0" * (-len(data) % size)

    folders = sorted({p.split("/")[0] for p in streams if "/" in p})
    top = sorted([p for p in streams if "/" not in p] + folders, key=lambda n: (len(n), n.upper()))
    names = ["Root Entry", *top]
    for folder in folders:
        names += sorted((p for p in streams if p.startswith(folder + "/")), key=lambda n: (len(n), n.upper()))
    index = {name: i for i, name in enumerate(names)}

    mini, minifat, big, place = b"", [], [], {}
    for path, data in streams.items():
        if len(data) < 4096:
            first = len(mini) // 64
            count = max(1, -(-len(data) // 64))
            minifat += [*range(first + 1, first + count), END]
            mini += pad(data, 64) or b"\0" * 64
            place[path] = first
        else:
            big.append(path)

    sectors, fat = [], []

    def put(data):
        first = len(sectors)
        chunks = [pad(data, 512)[i:i + 512] for i in range(0, max(len(data), 1), 512)]
        sectors.extend(chunks)
        fat.extend([*range(first + 1, first + len(chunks)), END])
        return first

    dir_sectors = -(-len(names) * 128 // 512)
    dir_start = put(b"\0" * (dir_sectors * 512))
    minifat_start = put(struct.pack(f"<{len(minifat)}I", *minifat) + b"\xff" * (-len(minifat) * 4 % 512)) if minifat else END
    mini_start = put(mini) if mini else END
    for path in big:
        place[path] = put(streams[path])
    fat_start = len(sectors)
    fat.append(FATSECT)
    sectors.append(struct.pack("<128I", *(fat + [FREE] * (128 - len(fat)))))

    def entry(name, kind, child=FREE, right=FREE, start=0, size=0):
        raw = name.encode("utf-16-le")
        return raw.ljust(64, b"\0") + struct.pack("<HBB3I", len(raw) + 2, kind, 1, FREE, right, child) + b"\0" * 36 + struct.pack("<IQ", start, size)

    def siblings(group):
        return {name: (index[group[i + 1]] if i + 1 < len(group) else FREE) for i, name in enumerate(group)}

    right = siblings(top)
    for folder in folders:
        right.update(siblings([n for n in names if n.startswith(folder + "/")]))
    table = [entry("Root Entry", 5, child=index[top[0]] if top else FREE, start=mini_start, size=len(mini))]
    for name in names[1:]:
        if name in folders:
            kids = [n for n in names if n.startswith(name + "/")]
            table.append(entry(name, 1, child=index[kids[0]], right=right[name]))
        else:
            table.append(entry(name.split("/")[-1], 2, right=right[name], start=place[name], size=len(streams[name])))
    directory = pad(b"".join(table), 512)
    for i in range(dir_sectors):
        sectors[dir_start + i] = directory[i * 512:(i + 1) * 512]

    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 6
    header += struct.pack("<8I", 0, 1, dir_start, 0, 4096, minifat_start, 1 if minifat else 0, END) + struct.pack("<I", 0)
    header += struct.pack("<109I", fat_start, *[FREE] * 108)
    return header + b"".join(sectors)


def hwp_record(tag, payload, level=0):
    if len(payload) < 0xFFF:
        return struct.pack("<I", tag | level << 10 | len(payload) << 20) + payload
    return struct.pack("<II", tag | level << 10 | 0xFFF << 20, len(payload)) + payload


def hwp_paragraph(text, level=0):
    text = text.replace("\t", "\t" + "\0" * 6 + "\t")              # 한글의 탭은 8자리를 차지한다
    return hwp_record(66, b"\0" * 22, level) + hwp_record(67, (text + "\r").encode("utf-16-le"), level + 1)


def make_hwp(paragraphs, compressed=True, flags=0, preview=""):
    section_def = "\x02" + "dces" + "\0\0\0" * 2 + "\x02"        # 구역 정의: 8자리를 차지하는 제어 문자
    body = hwp_paragraph(section_def[:8] + paragraphs[0]) + b"".join(hwp_paragraph(p, 1) for p in paragraphs[1:])
    if compressed:
        squeeze = zlib.compressobj(wbits=-15)
        body = squeeze.compress(body) + squeeze.flush()
    header = b"HWP Document File".ljust(32, b"\0") + struct.pack("<II", 0x05000300, flags | (1 if compressed else 0))
    return make_cfb({"FileHeader": header.ljust(256, b"\0"), "BodyText/Section0": body, "PrvText": preview.encode("utf-16-le"),
                     "DocInfo": b"\x01" * 100})


def test_cfb_reads_small_and_large_streams():
    big = bytes(range(256)) * 40                                  # 4096바이트를 넘으면 큰 구역에 들어간다
    cfb = Cfb(make_cfb({"작은것": b"abc", "큰것": big, "폴더/안쪽": b"x" * 200, "폴더/빈것": b""}))
    assert sorted(cfb.streams) == ["작은것", "큰것", "폴더/빈것", "폴더/안쪽"]
    assert cfb.read("작은것") == b"abc" and cfb.read("큰것") == big and cfb.read("폴더/안쪽") == b"x" * 200 and cfb.read("폴더/빈것") == b""
    for broken in (b"", b"PK\x03\x04" + b"\0" * 600, make_cfb({"a": b"1"})[:700]):
        with pytest.raises((ValueError, struct.error)):
            Cfb(broken)


def test_hwp_text(tmp_path):
    path = tmp_path / "문서.hwp"
    long = "긴 문단 " * 600                                        # 기록 크기를 따로 적는 큰 문단
    path.write_bytes(make_hwp(["예산 집행 계획", "표 안의\t글자와 😀 그림", long]))
    text = hwp_text(str(path))
    assert text.split("\n")[0] == " 예산 집행 계획" and "표 안의 글자와 😀 그림" in text and text.rstrip().endswith("긴 문단")
    path.write_bytes(make_hwp(["압축하지 않은 문서"], compressed=False))
    assert "압축하지 않은 문서" in hwp_text(str(path))
    path.write_bytes(make_hwp(["잠긴 본문"], flags=2, preview="미리보기 글"))       # 암호 문서는 미리보기 글만
    assert hwp_text(str(path)) == "미리보기 글"
    path.write_bytes(make_cfb({"FileHeader": b"Other Format".ljust(256, b"\0")}))
    with pytest.raises(ValueError):
        hwp_text(str(path))


def test_search_inside_hwp_and_pdf(tmp_path):
    (tmp_path / "옛 한글.hwp").write_bytes(make_hwp(["지체상금은 계약 금액의 일부로 한다"]))
    (tmp_path / "깨진.hwp").write_bytes(b"\xd0\xcf\x11\xe0 broken")
    hits = list(filesearch.search([tmp_path], "지체상금", content=True))
    assert [(h.name, h.where) for h in hits] == [("옛 한글.hwp", "내용")] and "지체상금은 계약 금액" in hits[0].snippet

    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "Delivery deadline 2026-12-20", fontsize=12)
    doc.save(tmp_path / "contract.pdf")
    doc.close()
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.7 broken")
    assert filesearch.PDF_OK
    hits = list(filesearch.search([tmp_path], "deadline", content=True))
    assert [(h.name, h.where) for h in hits] == [("contract.pdf", "내용")] and "Delivery deadline" in hits[0].snippet


# ---------------------------------------------------------------- 백업·복원, 고친 곳


def test_auto_backup_once_a_day_and_keeps_recent(tmp_path):
    s = Store(tmp_path / "t.db")
    assert s.auto_backup() is None                                     # 빈 자료는 남기지 않는다
    s.add("notes", title="남길 것")
    folder = tmp_path / "backups"
    folder.mkdir()
    for day in range(10, 20):
        (folder / f"worknote_202601{day}.db").write_bytes(b"old")
    made = s.auto_backup(keep=7)
    assert made is not None and made.exists() and s.auto_backup() is None      # 오늘은 한 번만
    names = sorted(p.name for p in folder.glob("worknote_*.db"))
    assert len(names) == 7 and names[0] == "worknote_20260114.db" and names[-1] == made.name
    copy = Store(made)
    assert [n["title"] for n in copy.all("notes")] == ["남길 것"]
    copy.close()
    s.close()


def test_restore_replaces_data_and_keeps_previous(tmp_path):
    old = Store(tmp_path / "old.db")
    old.add("notes", title="백업해 둔 메모")
    old.add("contacts", name="홍길동")
    old.backup(tmp_path / "b.db")
    old.close()

    (tmp_path / "now").mkdir()
    s = Store(tmp_path / "now" / "t.db")
    s.add("notes", title="지금 메모")
    counts = s.restore((tmp_path / "b.db").read_bytes())
    assert counts["notes"] == 1 and counts["contacts"] == 1
    assert [n["title"] for n in s.all("notes")] == ["백업해 둔 메모"]
    kept = list((tmp_path / "now" / "backups").glob("복원 전_*.db"))
    assert len(kept) == 1
    before = Store(kept[0])
    assert [n["title"] for n in before.all("notes")] == ["지금 메모"]
    before.close()
    s.add("notes", title="되살린 뒤에도 쓸 수 있다")
    s.close()


def test_restore_rejects_other_files(store, tmp_path):
    import sqlite3

    store.add("notes", title="그대로")
    other = sqlite3.connect(str(tmp_path / "other.db"))
    other.execute("CREATE TABLE x (a)")
    other.commit()
    other.close()
    broken = bytearray((tmp_path / "t.db").read_bytes())
    broken[100:1200] = b"\xff" * 1100
    for data in (b"hello", (tmp_path / "other.db").read_bytes(), bytes(broken)):
        with pytest.raises(ValueError):
            store.restore(data)
    assert [n["title"] for n in store.all("notes")] == ["그대로"]


def test_old_database_gets_missing_columns(tmp_path):
    import sqlite3

    db = sqlite3.connect(str(tmp_path / "t.db"))
    db.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '')")
    db.execute("INSERT INTO notes (title) VALUES ('옛 메모')")
    db.commit()
    db.close()
    s = Store(tmp_path / "t.db")
    assert s.all("notes")[0]["title"] == "옛 메모" and s.all("notes")[0]["pinned"] == 0
    s.update("notes", 1, color="blue")
    s.close()


def test_own_tasks_survive_purge_unless_blank(store):
    kept = store.add("actions", meeting_id=0, task="보고서 내기")
    store.add("actions", meeting_id=0, task="  ")
    store.purge_empty()
    assert [a["id"] for a in store.all("actions")] == [kept]


def test_api_rejects_wrong_value_types_and_reports_crashes(web):
    assert web("add", {"table": "notes", "values": {"title": {"a": 1}}})[0] == 400
    assert web("add", {"table": "notes", "values": {"pinned": "yes"}})[0] == 400
    status, note = web("add", {"table": "notes", "values": {"title": "됨", "pinned": 1}})
    assert status == 200 and note["pinned"] == 1
    def crash(_):
        raise RuntimeError("뜻밖의 문제")

    web.api.store.meeting_text = crash                                  # 안에서 예상 못 한 문제가 나도 답은 돌려준다
    status, body = web("meeting_text", {"id": 1})
    assert status == 500 and "문제" in body["error"]


def test_any_request_keeps_the_program_alive(web):
    web.api.last_seen = 0
    web("boot")
    assert web.api.last_seen > 0
    seen = web.api.last_seen = 1
    web("bye")
    assert web.api.last_seen == seen and web.api.bye_at is not None


def test_restore_over_http(web, tmp_path):
    web.api.store.add("notes", title="백업 속 메모")
    backup = tmp_path / "b.db"
    web.api.store.backup(backup)
    web.api.store.add("notes", title="나중에 쓴 메모")
    assert web("restore", raw=b"not a database")[0] == 400
    status, body = web("restore", raw=backup.read_bytes())
    assert status == 200 and body["counts"]["notes"] == 1
    assert [n["title"] for n in web("boot")[1]["notes"]] == ["백업 속 메모"]


def test_content_text_is_remembered_between_searches(tmp_path, monkeypatch):
    (tmp_path / "가.txt").write_text("예산 집행 내역", encoding="utf-8")
    reads = []
    real = filesearch.read_text
    monkeypatch.setattr(filesearch, "read_text", lambda p: reads.append(p) or real(p))
    monkeypatch.setattr(filesearch, "_texts", filesearch.TextCache())
    for word in ("예산", "집행", "없는말"):
        list(filesearch.search([tmp_path], word, content=True))
    assert len(reads) == 1
    time.sleep(0.01)
    (tmp_path / "가.txt").write_text("고친 내용 결산", encoding="utf-8")
    assert [h.name for h in filesearch.search([tmp_path], "결산", content=True)] == ["가.txt"] and len(reads) == 2


def test_text_cache_drops_oldest_when_full(tmp_path, monkeypatch):
    monkeypatch.setattr(filesearch, "read_text", lambda p: p[-1] * 40)
    cache = filesearch.TextCache(limit=100, each=50)
    for name in "abc":
        cache.get(f"/{name}", 1.0, 1)
    assert list(cache.items) == ["/b", "/c"] and cache.total == 80
    monkeypatch.setattr(filesearch, "read_text", lambda p: "x" * 60)    # 너무 긴 글은 기억하지 않는다
    assert len(cache.get("/d", 1.0, 1)) == 60 and "/d" not in cache.items


def test_cloud_only_files_are_not_read(tmp_path, monkeypatch):
    (tmp_path / "구름.txt").write_text("예산", encoding="utf-8")
    (tmp_path / "내 PC.txt").write_text("예산", encoding="utf-8")
    real = filesearch.walk

    def walk(*args, **kwargs):
        for name, folder, size, mtime, _ in real(*args, **kwargs):
            yield name, folder, size, mtime, 0x400000 if name.startswith("구름") else 0

    monkeypatch.setattr(filesearch, "walk", walk)
    monkeypatch.setattr(filesearch, "_texts", filesearch.TextCache())
    progress = filesearch.Progress()
    assert [h.name for h in filesearch.search([tmp_path], "예산", content=True, progress=progress)] == ["내 PC.txt"]
    assert progress.cloud == 1
    assert [h.name for h in filesearch.search([tmp_path], "구름")] == ["구름.txt"]          # 이름으로는 찾는다


def test_hwp_refuses_to_inflate_without_limit(tmp_path, monkeypatch):
    from worknote import hwp

    monkeypatch.setattr(hwp, "MAX_SECTION_BYTES", 2000)
    path = tmp_path / "큰.hwp"
    path.write_bytes(make_hwp(["가" * 5000]))
    assert len(hwp.hwp_text(str(path))) <= 1000


# ---------------------------------------------------------------- 두 번째 점검에서 고친 곳

from worknote import app as launcher


def test_reload_after_bye_keeps_the_program_running(web):
    web("bye")
    assert web.api.bye_at is not None
    web("boot")                                                         # 새로 고침: 닫힌다는 신호 뒤에 곧 다시 온다
    assert web.api.bye_at is None
    web("bye")
    assert get(f"{web.base}/?t={web.api.token}")[0] == 200 and web.api.bye_at is None


def test_should_exit_rules():
    leave = launcher.should_exit
    assert leave(100, 99, 95, True)                                     # 닫힌다고 알리고 4초 넘게 조용
    assert not leave(100, 99, 97, True)
    assert not leave(10_000, 0, None, True)                             # 창이 살아 있으면 조용해도 끄지 않는다
    assert not leave(100, 0, None, False) and leave(200, 0, None, False)        # 창이 끝났으면 가려진 창의 느린 소식만큼 기다린다
    assert not leave(200, 0, None, None) and leave(400, 0, None, None)          # 기본 브라우저 탭


def test_only_one_instance_holds_the_lock(tmp_path):
    first = launcher.acquire_lock(tmp_path)
    assert first is not None and launcher.acquire_lock(tmp_path) is None
    first.close()
    again = launcher.acquire_lock(tmp_path)
    assert again is not None
    again.close()


def test_broken_database_is_set_aside_and_backup_restored(tmp_path):
    s = Store(tmp_path / "worknote.db")
    s.add("notes", title="백업된 메모")
    assert s.auto_backup() is not None
    s.close()
    (tmp_path / "worknote.db").write_bytes(b"this is not a database at all" * 200)
    store, notice = launcher.open_store(tmp_path)
    assert [n["title"] for n in store.all("notes")] == ["백업된 메모"] and "자동 백업으로 되돌렸습니다" in notice
    assert len(list(tmp_path.glob("worknote_망가짐_*.db"))) == 1
    store.close()
    store, notice = launcher.open_store(tmp_path)                       # 멀쩡하면 아무 말도 없다
    assert notice == ""
    store.close()


def test_broken_database_without_backup_starts_fresh(tmp_path):
    (tmp_path / "worknote.db").write_bytes(b"garbage" * 500)
    store, notice = launcher.open_store(tmp_path)
    assert store.all("notes") == [] and "새로 시작" in notice
    store.close()


def test_backups_are_listed_and_restored_by_name(web, tmp_path):
    store = web.api.store
    store.add("notes", title="어제 메모")
    made = store.auto_backup()
    store.add("notes", title="오늘 메모")
    names = [b["name"] for b in web("backups")[1]["backups"]]
    assert names == [made.name]
    assert web("restore_saved", {"name": "../t.db"})[0] == 400
    status, body = web("restore_saved", {"name": made.name})
    assert status == 200 and body["counts"]["notes"] == 1
    kinds = sorted(b["auto"] for b in web("backups")[1]["backups"])
    assert kinds == [False, True]                                       # 되살리기 전 자료도 목록에 남는다


def test_import_contacts_tabs_duplicates_and_rollback(store, tmp_path):
    text = "이름\t전화\t사무실 전화\t휴대폰\n김철수\t02-123-4567\t\t01012345678\n이영희\t\t031-555-0100\t\n"
    assert store.import_contacts(text.encode("utf-16")) == (2, 0)
    people = {c["name"]: c for c in store.all("contacts")}
    assert people["김철수"]["phone"] == "02-123-4567" and people["김철수"]["mobile"] == "010-1234-5678"
    assert people["이영희"]["phone"] == "031-555-0100"
    assert store.import_contacts("이름;이메일\n박민수;park@example.com\n".encode()) == (1, 0)


def test_meeting_text_survives_empty_columns(store):
    mid = store.add("meetings", title="주간")
    store.db.execute("CREATE TABLE m2 AS SELECT * FROM meetings")
    store.db.execute("UPDATE m2 SET place = NULL")
    store.db.execute("DROP TABLE meetings")
    store.db.execute("ALTER TABLE m2 RENAME TO meetings")
    assert "주간" in store.meeting_text(mid)


def test_content_search_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(filesearch, "_texts", filesearch.TextCache())
    (tmp_path / "2024 계획.txt").write_text("예산 집행 내역", encoding="utf-8")
    (tmp_path / "보고서.txt").write_text("홍길동이 썼다", encoding="utf-8")
    (tmp_path / "[붙임1] 명단.txt").write_text("", encoding="utf-8")

    def found(text, content=True):
        return sorted(h.name for h in filesearch.search([tmp_path], text, content=content))

    assert found("예산 2024") == ["2024 계획.txt"]                      # 낱말마다 이름이나 내용 어느 쪽이든
    assert found("예산 2025") == []
    assert found("홍길동 ㅎㄱㄷ") == [] and found("홍길동 ㅂㄱㅅ") == ["보고서.txt"]     # 첫소리는 이름에서만 본다
    assert found("[붙임1]*", content=False) == ["[붙임1] 명단.txt"]


def test_office_text_keeps_paragraphs_apart_and_skips_metadata(tmp_path):
    path = tmp_path / "문서.docx"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", "<w:p><w:r><w:t>첫 문단 끝</w:t></w:r></w:p><w:p><w:r><w:t>시작</w:t></w:r></w:p>")
        z.writestr("docProps/app.xml", "<Application>Microsoft Office Word</Application>")
        z.writestr("[Content_Types].xml", "<Types>wordprocessingml</Types>")
    text = filesearch.read_text(str(path))
    assert "끝시작" not in text and "끝" in text and "시작" in text
    assert "Microsoft" not in text and "wordprocessingml" not in text


def test_failed_read_is_not_remembered(tmp_path, monkeypatch):
    answers = iter(["", "이제 읽힘"])
    monkeypatch.setattr(filesearch, "read_text", lambda p: next(answers))
    cache = filesearch.TextCache()
    assert cache.get("/x", 1.0, 1) == "" and cache.get("/x", 1.0, 1) == "이제 읽힘"


def test_index_rescans_when_nothing_found_and_stale(tmp_path):
    (tmp_path / "옛 파일.txt").write_text("x", encoding="utf-8")
    index = filesearch.Index()
    index.ensure([tmp_path])
    index.wait()
    (tmp_path / "방금 만든 파일.txt").write_text("x", encoding="utf-8")
    assert index.find("방금")["total"] == 0                             # 막 훑었으면 다시 훑지 않는다
    index.built_at -= 60
    first = index.find("방금")
    index.wait()
    assert first["total"] == 0 and index.find("방금")["total"] == 1


def test_looping_cfb_chain_fails_fast(tmp_path):
    import tracemalloc

    data = bytearray(make_hwp(["가나다"] * 400, compressed=False))      # 본문이 큰 구역 사슬에 들어가도록
    from worknote.hwp import Cfb

    cfb = Cfb(bytes(data))
    start, size = cfb.streams["BodyText/Section0"]
    assert size >= cfb.cutoff
    fat_sector = struct.unpack_from("<I", data, 76)[0]
    struct.pack_into("<I", data, (fat_sector + 1) * 512 + start * 4, start)    # 자기 자신을 가리키게
    tracemalloc.start()
    with pytest.raises(ValueError):
        Cfb(bytes(data)).read("BodyText/Section0")
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 20 * 1024 * 1024


def test_failed_open_releases_the_file(tmp_path, monkeypatch):
    import sqlite3

    closed = []
    real = sqlite3.connect

    class Tracking(sqlite3.Connection):
        def close(self):
            closed.append(True)
            super().close()

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real(*a, factory=Tracking, **k))
    (tmp_path / "t.db").write_bytes(b"garbage" * 500)
    with pytest.raises(sqlite3.DatabaseError):
        Store(tmp_path / "t.db")
    assert closed == [True]                                             # 잡고 있으면 Windows 에서 옮길 수 없다


# ---------------------------------------------------------------- 1.3.0: vCard, 다음 회의


def test_vcard_round_trip(store):
    store.add("contacts", name="홍길동", org="한국상사; 본사", dept="총무팀", position="과장", mobile="010-1234-5678",
              phone="02-123-4567", email="hong@example.com", memo="첫 줄\n둘째, 줄")
    data = store.contacts_vcf()
    assert data.count(b"BEGIN:VCARD") == 1 and b"TEL;TYPE=CELL:010-1234-5678" in data
    other = Store(":memory:")
    assert other.import_contacts(data) == (1, 0)
    c = other.all("contacts")[0]
    assert (c["name"], c["org"], c["dept"], c["position"], c["mobile"], c["phone"], c["email"], c["memo"]) == (
        "홍길동", "한국상사; 본사", "총무팀", "과장", "010-1234-5678", "02-123-4567", "hong@example.com", "첫 줄\n둘째, 줄")
    assert other.import_contacts(data) == (0, 1)
    other.close()


def test_vcard_from_phone_export(store):
    card = (
        "BEGIN:VCARD\r\nVERSION:2.1\r\nN:김;영희;;;\r\nTEL;CELL;PREF:+82 10-9876-5432\r\nTEL;WORK:031-555-0100\r\n"
        "EMAIL;HOME:kim@example.com\r\nORG:대한물산\r\nEND:VCARD\r\n"
        "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Smith;John;;;\r\nitem1.TEL:01055550101\r\nNOTE:긴 메모를 나눠\r\n  적었다\r\nEND:VCARD\r\n"
        "BEGIN:VCARD\r\nVERSION:3.0\r\nTEL:010-0000-0000\r\nEND:VCARD\r\n"                    # 이름이 없어도 번호는 버리지 않는다
    )
    assert store.import_contacts(card.encode()) == (3, 0)
    people = {c["name"]: c for c in store.all("contacts")}
    assert people["김영희"]["mobile"] == "010-9876-5432" and people["김영희"]["phone"] == "031-555-0100"
    assert people["김영희"]["org"] == "대한물산" and people["김영희"]["email"] == "kim@example.com"
    assert people["John Smith"]["mobile"] == "010-5555-0101" and people["John Smith"]["memo"] == "긴 메모를 나눠 적었다"


def test_next_meeting_carries_open_actions(store):
    mid = store.add("meetings", title="주간 회의", date="2026-12-14 10:00", place="3층", attendees="홍길동, 김영희", content="지난 내용")
    done = store.add("actions", meeting_id=mid, task="끝낸 일", done=1)
    left = store.add("actions", meeting_id=mid, task="남은 일", owner="홍길동")
    new = store.next_meeting(mid, "2026-12-21 10:00")
    m = store.get("meetings", new)
    assert (m["title"], m["place"], m["attendees"], m["date"], m["content"]) == ("주간 회의", "3층", "홍길동, 김영희", "2026-12-21 10:00", "")
    assert store.get("actions", left)["meeting_id"] == new and store.get("actions", done)["meeting_id"] == mid
    with pytest.raises(KeyError):
        store.next_meeting(9999, "")


def test_next_meeting_and_vcf_over_http(web):
    store = web.api.store
    mid = store.add("meetings", title="주간")
    store.add("actions", meeting_id=mid, task="넘길 일")
    status, body = web("next_meeting", {"id": mid, "date": "2026-12-21 10:00"})
    assert status == 200 and body["meeting"]["title"] == "주간"
    assert [a["meeting_id"] for a in body["actions"]] == [body["meeting"]["id"]]
    assert web("next_meeting", {"id": 9999})[0] == 400
    store.add("contacts", name="홍길동")
    status, data, headers = get(f"{web.base}/download/contacts.vcf?t={web.api.token}")
    assert status == 200 and b"FN:\xed\x99\x8d\xea\xb8\xb8\xeb\x8f\x99" in data and ".vcf" in headers["Content-Disposition"]


# ---------------------------------------------------------------- 1.4.0: 문서 도구 (한글 용량 줄이기)


def _hwpx(path, big=True):
    from test_shrink import make, photo, pic
    return make(path, {"a": ("a.png", photo(1800, 1200) if big else photo(300, 200))}, pic("a", 3, 2))


def _wait_job(web, job, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        status, body = web("doc_poll", {"job": job})
        if body["done"]:
            return body
        time.sleep(0.1)
    raise AssertionError("작업이 끝나지 않음")


def test_doc_folder_and_files(web, tmp_path):
    root = tmp_path / "보낼 문서"
    (root / "하위").mkdir(parents=True)
    _hwpx(root / "보고서.hwpx")
    _hwpx(root / "하위" / "첨부.hwpx")
    (root / "메모.txt").write_text("x")
    (root / "~$보고서.hwpx").write_bytes(b"lock")
    status, body = web("doc_folder", {"path": str(root)})
    assert status == 200 and [f["name"] for f in body["files"]] == ["보고서.hwpx"]
    _, body = web("doc_folder", {"path": str(root), "recursive": True})
    assert sorted(f["name"] for f in body["files"]) == ["보고서.hwpx", "첨부.hwpx"]
    assert web("doc_folder", {"path": str(root / "없음")})[0] == 400
    _, body = web("doc_files", {"paths": [str(root / "보고서.hwpx"), str(root / "메모.txt"), str(root / "없음.hwpx"), 3]})
    assert [f["name"] for f in body["files"]] == ["보고서.hwpx"] and body["files"][0]["size"] > 0


def test_doc_shrink_job(web, tmp_path):
    a, b = _hwpx(tmp_path / "가.hwpx"), tmp_path / "나.hwpx"
    b.write_bytes(b"not a zip")
    status, body = web("doc_start", {"tool": "shrink", "paths": [str(a), str(b), str(a)], "options": {"preset": "small"}})
    assert status == 200
    result = _wait_job(web, body["job"])
    first, second = result["items"]                             # 같은 경로는 한 번만
    assert first["status"] == "완료" and first["result"]["output"].endswith("가_용량줄임.hwpx") and first["result"]["saved"] > 0
    assert second["status"] == "오류" and "hwpx" in second["error"]
    assert (tmp_path / "가_용량줄임.hwpx").exists()
    assert web("doc_start", {"tool": "shrink", "paths": []})[0] == 400
    assert web("doc_start", {"tool": "없는기능", "paths": [str(a)]})[0] == 400
    assert web("doc_poll", {"job": "old"})[1]["stale"]


def test_doc_job_stop_and_busy(web, tmp_path):
    paths = [str(_hwpx(tmp_path / f"{i}.hwpx")) for i in range(6)]
    _, body = web("doc_start", {"tool": "shrink", "paths": paths, "options": {"target_mb": 0.001}})
    assert "진행 중" in web("doc_start", {"tool": "shrink", "paths": paths[:1]})[1]["error"]
    web("doc_stop")
    result = _wait_job(web, body["job"])
    assert result["stopped"] and any(i["status"] == "취소됨" for i in result["items"])
    assert not list(tmp_path.glob("*.partial"))


def test_doc_locate_dropped_files(web, tmp_path):
    root = tmp_path / "찾을 곳"
    root.mkdir()
    a = _hwpx(root / "보고서.hwpx")
    copy = tmp_path / "다른곳"
    copy.mkdir()
    st = a.stat()
    files = [{"name": "보고서.hwpx", "size": st.st_size, "mtime": st.st_mtime * 1000},
             {"name": "보고서.hwpx", "size": st.st_size + 1},                   # 크기가 다르면 다른 파일
             {"name": "없는.hwpx", "size": 1}]
    status, body = web("doc_locate", {"folders": [str(root)], "files": files})
    assert status == 200 and body["files"][0]["path"] == str(a) and body["files"][1:] == [None, None]
    shutil.copy2(a, copy / "보고서.hwpx")                          # 이름·크기·고친 때가 같은 사본이 둘이면 고르지 않는다
    web.api.index.ensure([str(root), str(copy)], refresh=True)
    _, body = web("doc_locate", {"folders": [str(root), str(copy)], "files": files[:1]})
    assert body["files"] == [None]


def test_dropped_files_not_in_the_index(web, tmp_path, monkeypatch):
    """색인을 만든 뒤에 생긴 파일, 사진 폴더의 파일, 아예 모르는 곳의 파일."""
    from worknote import doctools, forms

    monkeypatch.setattr(doctools.Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("OneDrive", raising=False)
    monkeypatch.setattr(forms, "default_folder", lambda: str(tmp_path / "home" / "Documents" / "서식"))
    root, shots = tmp_path / "찾을 곳", tmp_path / "home" / "Pictures" / "Screenshots"
    for folder in (root, shots):
        folder.mkdir(parents=True)

    def ask(path):
        st = path.stat()
        return web("doc_locate", {"folders": [str(root)], "files": [{"name": path.name, "size": st.st_size, "mtime": st.st_mtime * 1000}]})[1]["files"][0]

    (root / "먼저.jpg").write_bytes(b"1")
    assert ask(root / "먼저.jpg")
    for path in (root / "나중.jpg", shots / "화면.png"):
        path.write_bytes(b"22")
        assert ask(path)["path"] == str(path)
    shutil.copy2(root / "나중.jpg", shots / "나중.jpg")
    assert ask(root / "나중.jpg") is None                          # 어느 것인지 알 수 없다

    api, kept = web.api, tmp_path / "home" / "Documents" / "서무비서 받은 파일"
    first = api.do_doc_receive(b"photo", "a/사진.jpg", 1_700_000_000.5)
    assert first["file"]["path"] == str(kept / "a_사진.jpg") and first["folder"] == str(kept)
    assert abs((kept / "a_사진.jpg").stat().st_mtime - 1_700_000_000.5) < 1
    assert api.do_doc_receive(b"photo", "a_사진.jpg")["file"]["path"] == first["file"]["path"]      # 같은 것은 또 만들지 않는다
    assert api.do_doc_receive(b"other", "a_사진.jpg")["file"]["name"] == "a_사진 (2).jpg"
    from worknote.server import ApiError

    with pytest.raises(ApiError):
        api.do_doc_receive(b"x", "나쁜.exe")
    assert len(list(kept.iterdir())) == 2


# ---------------------------------------------------------------- 문서 도구: 개인정보 가리기

@pytest.fixture
def masker_home(tmp_path, monkeypatch):
    """처리 대장이 사용자의 진짜 대장(APPDATA/PDF-Masker)에 적히지 않게 한다."""
    pytest.importorskip("pymupdf")
    home = tmp_path / "pm-home"
    monkeypatch.setenv("PDF_MASKER_HOME", str(home))
    return home


def _pii_pdf(path, text="Tel 010-1234-5678  mail hong@example.com"):
    import pymupdf

    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        pdf.save(str(path))
    return path


def _pdf_text(path):
    import pymupdf

    with pymupdf.open(path) as pdf:
        return pdf[0].get_text()


def test_mask_kinds(web, masker_home):
    status, body = web("mask_kinds")
    assert status == 200 and body["available"] and ".pdf" in body["exts"] and ".hwpx" in body["exts"]
    defaults = {code: on for code, _, on in body["kinds"]}
    assert defaults["rrn"] and defaults["mobile"] and not defaults["biz"] and not defaults["corp"]


def test_mask_scan_does_not_write_files(web, tmp_path, masker_home):
    src = _pii_pdf(tmp_path / "민원.pdf")
    _, body = web("doc_start", {"tool": "scan", "paths": [str(src)], "options": {}})
    item = _wait_job(web, body["job"])["items"][0]
    r = item["result"]
    assert item["status"] == "완료" and r["scanned"] and r["total"] == 2 and r["output"] == ""
    assert dict(r["counts"]) == {"휴대전화번호": 1, "이메일 주소": 1}
    assert all("5678" not in f["value"] and "hong@" not in f["value"] for f in r["findings"])   # 화면에는 일부만
    assert not list(tmp_path.glob("*_마스킹*"))
    assert not (masker_home / "ledger.jsonl").exists()                # 검사는 대장에 적지 않는다


def test_mask_job_writes_result_and_ledger(web, tmp_path, masker_home):
    src = _pii_pdf(tmp_path / "민원.pdf")
    options = {"kinds": ["mobile", "없는종류"], "exceptions": [], "keywords": "", "partial": False}
    _, body = web("doc_start", {"tool": "mask", "paths": [str(src)], "options": options})
    r = _wait_job(web, body["job"])["items"][0]["result"]
    out = tmp_path / "민원_마스킹.pdf"
    assert r["output"] == str(out) and r["total"] == 1 and r["remaining"] == 0
    text = _pdf_text(out)
    assert "010-1234-5678" not in text and "hong@example.com" in text      # 고른 항목만 가린다
    assert "010-1234-5678" in _pdf_text(src)                                # 원본은 그대로
    ledger = (masker_home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(ledger) == 1 and json.loads(ledger[0])["결과 파일"] == str(out)

    # 다시 가리면 앞 결과를 덮어쓰지 않는다
    _, body = web("doc_start", {"tool": "mask", "paths": [str(src)], "options": options})
    assert _wait_job(web, body["job"])["items"][0]["result"]["output"] == str(tmp_path / "민원_마스킹(2).pdf")

    status, data, headers = get(f"{web.base}/download/ledger.xlsx?t={web.api.token}")
    assert status == 200 and data[:2] == b"PK" and "%EC%B2%98%EB%A6%AC%EB%8C%80%EC%9E%A5" in headers["Content-Disposition"]
    assert get(f"{web.base}/download/ledger.xlsx")[0] == 403


def test_mask_keywords_and_exceptions(web, tmp_path, masker_home):
    src = _pii_pdf(tmp_path / "a.pdf", "Office 02-2100-1234  Mobile 010-1234-5678  Project Alpha")
    options = {"kinds": ["phone", "mobile"], "keywords": ["Alpha"], "exceptions": ["02-2100-1234"]}
    _, body = web("doc_start", {"tool": "mask", "paths": [str(src)], "options": options})
    text = _pdf_text(_wait_job(web, body["job"])["items"][0]["result"]["output"])
    assert "02-2100-1234" in text and "010-1234-5678" not in text and "Alpha" not in text


def test_mask_errors_are_friendly(web, tmp_path, masker_home):
    import pymupdf

    locked = tmp_path / "암호.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "010-1234-5678")
        pdf.save(str(locked), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    old = tmp_path / "옛 문서.hwp"
    old.write_bytes(b"x")
    _, body = web("doc_start", {"tool": "mask", "paths": [str(locked), str(old), str(tmp_path / "없는.pdf")], "options": {}})
    first, second, third = _wait_job(web, body["job"])["items"]
    assert first["status"] == "오류" and "암호" in first["error"]
    assert second["status"] == "오류" and "다룰 수 없는" in second["error"]
    assert third["status"] == "오류" and "파일이 없습니다" in third["error"]
    assert not list(tmp_path.glob("*_마스킹*"))


def _run(web, tool, paths, options=None, files=None):
    status, body = web("doc_start", {"tool": tool, "paths": [str(p) for p in paths], "options": options or {}, "files": files or {}})
    assert status == 200, body
    return _wait_job(web, body["job"])["items"]


@pytest.mark.parametrize("rotation", [0, 90])
def test_mask_pick_on_page(web, tmp_path, masker_home, rotation):
    """쪽 그림에서 찾은 곳을 빼고, 못 찾은 곳을 끌어서 더한다 (돌아간 쪽에서도 보이는 자리 그대로)."""
    import pymupdf

    src = tmp_path / "민원.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Tel 010-1234-5678")
        page.insert_text((72, 120), "mail hong@example.com")
        page.insert_text((72, 300), "SIGNATURE")
        page.set_rotation(rotation)
        sign = page.search_for("SIGNATURE")[0] * page.rotation_matrix
        w, h = page.rect.width, page.rect.height
        pdf.new_page()
        pdf.save(str(src))
    result = _run(web, "scan", [src])[0]["result"]
    ask = {"path": str(src), "page": 0, "stamp": result["stamp"], "width": 600}
    status, shown = web("doc_page", ask)
    assert status == 200 and shown["pages"] == 2 and shown["found_on"] == [0] and shown["image"].startswith("data:image/png;base64,")
    assert [b["kind"] for b in shown["boxes"]] == ["휴대전화번호", "이메일 주소"]
    assert all(0 <= v <= 1 for b in shown["boxes"] for r in b["view"] for v in r)
    assert web("doc_page", {**ask, "page": 99})[1]["page"] == 1                      # 없는 쪽은 마지막 쪽
    phone = shown["boxes"][0]["rects"]
    picks = {"stamp": result["stamp"], "pages": {"0": {"exclude": [phone], "add": [[sign.x0 / w, sign.y0 / h, sign.x1 / w, sign.y1 / h]]}}}
    item = _run(web, "mask", [src], files={str(src): {"picks": picks}})[0]
    text = _pdf_text(item["result"]["output"])
    assert "010-1234-5678" in text and "hong@" not in text and "SIGNATURE" not in text
    assert item["result"]["remaining"] == 0 and item["result"]["skipped"] == 1

    # 설정을 바꿔 다시 검사하면, 맞지 않게 된 '뺀 곳'은 알려 주고 가릴 때도 쓰지 않는다
    again = _run(web, "scan", [src], {"partial": True}, {str(src): {"picks": picks}})[0]["result"]
    assert again["stale"] == [[0, 0]]
    assert _run(web, "scan", [src], files={str(src): {"picks": picks}})[0]["result"]["stale"] == []

    _pii_pdf(src, "changed 010-9999-8888")                                              # 고른 뒤 파일이 바뀌면 엉뚱한 곳을 가리지 않는다
    item = _run(web, "mask", [src], files={str(src): {"picks": picks}})[0]
    assert item["status"] == "오류" and "바뀌었습니다" in item["error"]
    status, body = web("doc_page", ask)
    assert status == 400 and "바뀌었습니다" in body["error"]


def test_mask_locked_pdf_with_password(web, tmp_path, masker_home):
    import pymupdf

    src = tmp_path / "암호.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Tel 010-1234-5678")
        pdf.save(str(src), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw-비밀", owner_pw="x")
    item = _run(web, "scan", [src])[0]
    assert item["locked"] and "암호 넣기" in item["error"]
    item = _run(web, "scan", [src], files={str(src): {"password": "틀림"}})[0]
    assert item["locked"] and "맞지 않습니다" in item["error"]
    files = {str(src): {"password": "pw-비밀"}}
    result = _run(web, "scan", [src], files=files)[0]["result"]
    assert result["total"] == 1
    assert web("doc_page", {"path": str(src), "page": 0, "stamp": result["stamp"], "password": "pw-비밀"})[1]["pages"] == 1
    assert web("doc_page", {"path": str(src), "page": 0, "stamp": result["stamp"]})[0] == 400
    item = _run(web, "mask", [src], files=files)[0]
    assert "1234-5678" not in _pdf_text(item["result"]["output"])
    assert "비밀" not in json.dumps(item, ensure_ascii=False) + (masker_home / "ledger.jsonl").read_text(encoding="utf-8")


def test_mask_many_files_into_one_folder(web, tmp_path, masker_home):
    """여러 프로세스로 처리해도 같은 이름은 번호를 붙여 따로 저장하고, 대장에 한 줄씩 적는다."""
    paths = []
    for i in range(5):
        folder = tmp_path / f"부서{i}"
        folder.mkdir()
        paths.append(_pii_pdf(folder / "명단.pdf", f"Tel 010-1234-000{i}"))
    paths.append(tmp_path / "없는.pdf")
    out = tmp_path / "결과"
    out.mkdir()
    items = _run(web, "mask", paths, {"out_dir": str(out)})
    assert [i["status"] for i in items] == ["완료"] * 5 + ["오류"]
    assert sorted(p.name for p in out.iterdir()) == ["명단_마스킹(2).pdf", "명단_마스킹(3).pdf", "명단_마스킹(4).pdf", "명단_마스킹(5).pdf", "명단_마스킹.pdf"]
    assert len({i["result"]["output"] for i in items[:5]}) == 5
    assert len((masker_home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()) == 5
    status, body = web("doc_start", {"tool": "mask", "paths": [str(paths[0])], "options": {"out_dir": str(tmp_path / "없음")}})
    assert status == 400 and "저장할 폴더" in body["error"]


def test_mask_continues_when_worker_processes_die(web, tmp_path, masker_home, monkeypatch):
    """하위 프로세스가 죽으면 끝나지 않은 파일만 하나씩 다시 한다 (대장에 두 번 적지 않는다)."""
    from concurrent.futures import Future
    from concurrent.futures.process import BrokenProcessPool

    from pdf_masker import workers

    class Dying:
        def __init__(self, size):
            self.n, self.size = 0, size

        def submit(self, fn, *args):
            f = Future()
            if fn is os.getpid:                                                         # 프로세스가 켜지는지 보는 첫 일
                f.set_result(1)
                return f
            self.n += 1
            if self.n == 1 or self.size == 1:
                f.set_result(fn(*args))
            else:
                f.set_exception(BrokenProcessPool("죽음"))
            return f

        def shutdown(self, **_):
            pass

    monkeypatch.setattr(workers, "worker_count", lambda: 2)
    monkeypatch.setattr(workers, "new_pool", Dying)
    paths = [_pii_pdf(tmp_path / f"{i}.pdf") for i in range(4)]
    items = _run(web, "mask", paths)
    assert [i["status"] for i in items] == ["완료"] * 4
    assert [Path(i["result"]["output"]).name for i in items] == [f"{i}_마스킹.pdf" for i in range(4)]
    assert len((masker_home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()) == 4


def _kill_worker(src, dst, *_):
    """프로세스를 죽이는 파일 흉내. 만들다 만 결과를 남긴다."""
    Path(dst).write_bytes(b"half")
    if "나쁨" in str(src):
        os._exit(1)
    from pdf_masker.masker import MaskResult

    return MaskResult(source=Path(src), output=Path(dst))


def test_file_that_kills_worker_fails_alone(web, tmp_path, masker_home, monkeypatch):
    """프로세스를 죽이는 파일은 그 파일만 오류로 두고, 서무비서와 나머지 파일은 멀쩡하다."""
    from pdf_masker import masker

    monkeypatch.setattr(masker, "mask_file", _kill_worker)
    paths = [_pii_pdf(tmp_path / f"{n}.pdf") for n in ("1", "나쁨", "2", "3")]
    items = _run(web, "mask", paths)
    assert [i["status"] for i in items] == ["완료", "오류", "완료", "완료"] and "멈췄습니다" in items[1]["error"]
    assert sorted(p.name for p in tmp_path.glob("*_마스킹*")) == ["1_마스킹.pdf", "2_마스킹.pdf", "3_마스킹.pdf"]


def _fail_halfway(src, dst, *_):
    Path(dst).write_bytes(b"half")
    raise OSError(28, "No space left on device")


def test_failed_file_leaves_no_result(web, tmp_path, masker_home, monkeypatch):
    from pdf_masker import masker, workers

    monkeypatch.setattr(masker, "mask_file", _fail_halfway)
    src = _pii_pdf(tmp_path / "a.pdf")
    assert _run(web, "mask", [src])[0]["status"] == "오류" and not list(tmp_path.glob("*_마스킹*"))
    monkeypatch.setattr(workers, "new_pool", lambda size: None)                         # 프로세스를 켤 수 없는 PC 에서도 같다
    assert _run(web, "mask", [src])[0]["status"] == "오류" and not list(tmp_path.glob("*_마스킹*"))
    monkeypatch.undo()


def test_mask_without_worker_processes(web, tmp_path, masker_home, monkeypatch):
    from pdf_masker import workers

    monkeypatch.setattr(workers, "new_pool", lambda size: None)
    items = _run(web, "mask", [_pii_pdf(tmp_path / f"{i}.pdf") for i in range(2)])
    assert [i["status"] for i in items] == ["완료"] * 2 and "5678" not in _pdf_text(items[0]["result"]["output"])


def test_closing_program_removes_half_made_results(tmp_path, masker_home, monkeypatch):
    from pdf_masker import workers
    from worknote import doctools

    stopped = []
    monkeypatch.setattr(workers, "terminate", stopped.append)
    half, jobs = tmp_path / "a_마스킹.pdf", doctools.Jobs()
    half.write_bytes(b"half")
    jobs.close()                                                                        # 하던 일이 없으면 아무것도 하지 않는다
    jobs.job = {"done": False, "cancel": threading.Event(), "pool": "풀", "writing": {"a.pdf": half}}
    jobs.close()
    assert stopped == ["풀"] and jobs.job["cancel"].is_set() and not half.exists()


def test_old_masker_settings_are_carried_over(web, masker_home):
    assert web("mask_kinds")[1]["previous"] == {}
    masker_home.mkdir()
    (masker_home / "settings.json").write_text(json.dumps({"kinds": {"rrn": True, "email": False, "모름": True}, "exceptions": "02-1234-5678",
        "keywords": "", "out_dir": "C:/결과", "partial": True, "clear_meta": False, "check_updates": True}), encoding="utf-8")
    assert web("mask_kinds")[1]["previous"] == {"kinds": ["rrn"], "exceptions": "02-1234-5678", "out_dir": "C:/결과", "partial": True, "clear_metadata": False}


def test_doc_files_for_masking(web, tmp_path):
    for name in ("a.pdf", "b.xlsx", "c.hwpx", "d.txt"):
        (tmp_path / name).write_bytes(b"x")
    paths = [str(tmp_path / n) for n in ("a.pdf", "b.xlsx", "c.hwpx", "d.txt")]
    _, body = web("doc_files", {"paths": paths, "exts": [".pdf", ".xlsx", ".hwpx"]})
    assert [f["name"] for f in body["files"]] == ["a.pdf", "b.xlsx", "c.hwpx"]
    _, body = web("doc_folder", {"path": str(tmp_path), "exts": [".pdf", ".xlsx"]})
    assert [f["name"] for f in body["files"]] == ["a.pdf", "b.xlsx"]


# ---------------------------------------------------------------- 파일 찾기 미리보기

from worknote import preview as _preview


def _zip(path, parts: dict):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return str(path)


def _png(w=40, h=30):
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


def test_preview_hwpx_text_in_order_and_thumb(tmp_path):
    p = _zip(tmp_path / "a.hwpx", {
        "Contents/section1.xml": "<hs:sec><hp:p><hp:t>둘째 구역</hp:t></hp:p></hs:sec>",
        "Contents/section0.xml": "<hs:sec><hp:p><hp:t>첫째 구역</hp:t></hp:p><hp:p><hp:t>다음 &amp; 줄</hp:t></hp:p></hs:sec>",
        "Contents/header.xml": "<hh:head>꾸밈새 정의</hh:head>",
        "Preview/PrvImage.png": _png(),
    })
    r = _preview.info(p)
    assert r["kind"] == "doc" and r["thumb"] and "꾸밈새" not in r["text"]
    assert r["text"].index("첫째 구역") < r["text"].index("다음 & 줄") < r["text"].index("둘째 구역")
    mime, data = _preview.image(p)
    assert mime == "image/png" and data.startswith(b"\x89PNG")


def test_preview_docx_and_pptx(tmp_path):
    d = _zip(tmp_path / "a.docx", {"word/document.xml": "<w:document><w:p><w:r><w:t>공문 본문</w:t></w:r></w:p></w:document>",
                                    "word/styles.xml": "<w:styles>스타일</w:styles>"})
    r = _preview.info(d)
    assert r["kind"] == "doc" and r["text"] == "공문 본문" and not r["thumb"]
    with pytest.raises(_preview.PreviewError):
        _preview.image(d)                       # 저장된 미리보기 그림이 없다
    s = _zip(tmp_path / "a.pptx", {"ppt/slides/slide2.xml": "<p:sld><a:t>둘째 장</a:t></p:sld>",
                                    "ppt/slides/slide1.xml": "<p:sld><a:t>첫 장</a:t></p:sld>"})
    text = _preview.info(s)["text"]
    assert text.index("슬라이드 1") < text.index("첫 장") < text.index("슬라이드 2") < text.index("둘째 장")


def test_preview_excel_sheets(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "명단"
    ws.append(["이름", "부서"])
    ws.append(["홍길동", None])
    for i in range(_preview.MAX_ROWS + 5):
        wb.create_sheet("긴 시트") if i == 0 else None
        wb["긴 시트"].append([i])
    wb.save(tmp_path / "a.xlsx")
    sheets = _preview.info(str(tmp_path / "a.xlsx"))["sheets"]
    assert sheets[0] == {"name": "명단", "rows": [["이름", "부서"], ["홍길동"]], "more": False}
    assert sheets[1]["more"] and len(sheets[1]["rows"]) == _preview.MAX_ROWS


def test_preview_text_image_and_others(tmp_path):
    t = tmp_path / "메모.txt"
    t.write_text("첫 줄\n\n\n\n둘째 줄", encoding="utf-8")
    r = _preview.info(str(t))
    assert r["kind"] == "text" and r["text"] == "첫 줄\n\n둘째 줄"
    big = tmp_path / "big.txt"
    big.write_text("가" * (_preview.MAX_TEXT + 10), encoding="utf-8")
    r = _preview.info(str(big))
    assert r["cut"] and len(r["text"]) == _preview.MAX_TEXT
    png = tmp_path / "사진.png"
    png.write_bytes(_png(2400, 1200))
    assert _preview.info(str(png))["kind"] == "image"
    mime, data = _preview.image(str(png), width=99999)
    assert mime == "image/png" and data == png.read_bytes()         # 작은 그림은 그대로
    bmp = tmp_path / "그림.bmp"
    from PIL import Image
    Image.new("RGB", (2400, 1200)).save(bmp)
    mime, data = _preview.image(str(bmp), width=500)
    import io
    assert mime == "image/jpeg" and Image.open(io.BytesIO(data)).size[0] <= 500
    other = tmp_path / "a.exe"
    other.write_bytes(b"MZ")
    assert _preview.info(str(other))["kind"] == "none" and _preview.info(str(other))["note"]
    with pytest.raises(_preview.PreviewError):
        _preview.info(str(tmp_path / "없음.txt"))


def test_preview_pdf_pages(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    for i in range(3):
        doc.new_page().insert_text((72, 72), f"page {i}")
    doc.save(tmp_path / "a.pdf")
    doc.close()
    p = str(tmp_path / "a.pdf")
    r = _preview.info(p)
    assert r["kind"] == "pdf" and r["pages"] == 3
    mime, data = _preview.image(p, page=2, width=300)
    from PIL import Image
    import io
    assert mime == "image/png" and Image.open(io.BytesIO(data)).size[0] == 300
    with pytest.raises(_preview.PreviewError):
        _preview.image(p, page=3)
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.4 broken")
    assert _preview.info(str(tmp_path / "broken.pdf"))["note"]


def test_api_preview_needs_token(web, tmp_path):
    png = tmp_path / "a.png"
    png.write_bytes(_png())
    status, r = web("preview", {"path": str(png)})
    assert status == 200 and r["kind"] == "image"
    assert web("preview", {"path": str(tmp_path / "없음.png")})[0] == 400
    from urllib.parse import quote
    url = f"{web.base}/preview?path={quote(str(png))}&page=0&w=400"
    assert get(url)[0] == 403 and get(url + "&t=wrong")[0] == 403
    status, body, headers = get(url + f"&t={web.api.token}")
    assert status == 200 and body == png.read_bytes() and headers["Content-Type"] == "image/png"
    assert get(f"{web.base}/preview?t={web.api.token}&path={quote(str(tmp_path / 'x.png'))}")[0] == 404


# ---------------------------------------------------------------- 서무비서 업데이트

from worknote import updates as _updates


def _rel(tag, assets=("WorkNote.exe", "WorkNote-SHA256SUMS.txt"), **kw):
    return {"tag_name": tag, "html_url": f"https://github.com/x/releases/tag/{tag}", "body": "고친 점",
            "assets": [{"name": n, "browser_download_url": f"https://github.com/x/releases/download/{tag}/{n}"} for n in assets], **kw}


def test_update_picks_newest_worknote_release():
    releases = [_rel("v9.0.0"), _rel("worknote-v1.10.0"), _rel("worknote-v1.9.3"),
                _rel("worknote-v2.0.0", draft=True), _rel("worknote-v3.0.0", prerelease=True), "bad", {}]
    best = _updates.pick_latest([r for r in releases if isinstance(r, dict)])
    assert best.version == "1.10.0" and best.can_self_update and best.notes == "고친 점"
    assert _updates.pick_latest([_rel("worknote-v1.0.0", assets=("WorkNote.exe",))]).can_self_update is False
    evil = _rel("worknote-v1.0.0")
    evil["assets"][0]["browser_download_url"] = "https://evil.example/WorkNote.exe"
    assert not _updates.pick_latest([evil]).can_self_update          # github.com 이 아닌 주소는 받지 않는다
    assert _updates.pick_latest({"message": "rate limit"}) is None
    assert _updates.is_newer("1.10.0", "1.9.9") and not _updates.is_newer("1.5.0", "1.5.0")
    assert _updates.parse_version("worknote-v1.5.0") == (1, 5, 0)


def test_update_check_states(monkeypatch):
    monkeypatch.setattr(_updates, "latest_release", lambda: _updates.pick_latest([_rel("worknote-v99.0.0")]))
    result, release = _updates.check()
    assert result["state"] == "new" and release.version == "99.0.0" and result["self_update"] is False
    monkeypatch.setattr(_updates, "latest_release", lambda: _updates.pick_latest([_rel("worknote-v0.1.0")]))
    assert _updates.check() == ({"state": "latest", "current": _updates.__version__}, None)

    def offline():
        raise urllib.error.URLError("막힘")
    monkeypatch.setattr(_updates, "latest_release", offline)
    result, release = _updates.check()
    assert result["state"] == "error" and "막힘" in result["error"] and release is None


class _Resp:
    def __init__(self, data):
        import io
        self.body, self.headers = io.BytesIO(data), {"Content-Length": str(len(data))}

    def read(self, n=-1):
        return self.body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_update_download_checks_hash(monkeypatch, tmp_path):
    import hashlib
    exe = b"MZ new program" * 1000
    good = hashlib.sha256(exe).hexdigest()
    sums = {"text": f"{'0' * 64}  PDF-Masker.exe\n{good} *WorkNote.exe\n"}
    monkeypatch.setattr(_updates, "_open", lambda url, timeout: _Resp(sums["text"].encode() if url.endswith(".txt") else exe))
    release = _updates.pick_latest([_rel("worknote-v9.0.0")])
    seen = []
    path = _updates.download(release, tmp_path, progress=seen.append)
    assert path.read_bytes() == exe and seen[-1] == 1.0
    sums["text"] = f"{'a' * 64}  WorkNote.exe\n"
    with pytest.raises(_updates.UpdateError, match="체크섬"):
        _updates.download(release, tmp_path)
    assert not (tmp_path / "WorkNote.new.exe").exists()
    sums["text"] = "nothing here"
    with pytest.raises(_updates.UpdateError):
        _updates.download(release, tmp_path)


def test_update_install_and_rollback(tmp_path, monkeypatch):
    exe, new = tmp_path / "WorkNote.exe", tmp_path / "WorkNote.new.exe"
    exe.write_bytes(b"old")
    new.write_bytes(b"new")
    _updates.install(new, exe)
    assert exe.read_bytes() == b"new" and (tmp_path / "WorkNote.old.exe").read_bytes() == b"old" and not new.exists()
    assert _updates.cleanup_old(exe) and not (tmp_path / "WorkNote.old.exe").exists() and not _updates.cleanup_old(exe)
    new.write_bytes(b"newer")
    real = os.replace

    def flaky(a, b):
        if str(a).endswith("new.exe"):
            raise PermissionError("잠김")
        return real(a, b)
    monkeypatch.setattr(_updates.os, "replace", flaky)
    with pytest.raises(_updates.UpdateError, match="되돌렸"):
        _updates.install(new, exe)
    assert exe.read_bytes() == b"new"                               # 원래 프로그램이 제자리에


def test_api_update_flow(web, tmp_path, monkeypatch):
    api = web.api
    fake = _updates.pick_latest([_rel("worknote-v9.0.0")])
    monkeypatch.setattr(api.updates, "check", lambda: ({"state": "new", "release": fake.as_dict()}, fake))
    status, r = web("update_start")
    assert status == 400 and "파이썬" in r["error"]                  # 파이썬으로 실행 중
    exe = tmp_path / "WorkNote.exe"
    exe.write_bytes(b"old")
    monkeypatch.setattr(api.updates, "current_exe", lambda: exe)
    assert "확인" in web("update_start")[1]["error"]                 # 아직 확인 전
    assert web("update_check")[1]["state"] == "new"
    api.web_opener = web.opened.append
    web("update_page")
    assert web.opened[-1] == fake.url

    def fake_download(release, folder, progress=None, cancel=None):
        progress(0.5)
        (folder / "WorkNote.new.exe").write_bytes(b"new")
        return folder / "WorkNote.new.exe"
    monkeypatch.setattr(api.updates, "download", fake_download)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    status, r = web("update_start")
    assert status == 200 and r["state"] in ("downloading", "restarting")
    for _ in range(100):
        if api.restart_to:
            break
        _threading.Event().wait(0.02)
    assert api.restart_to == exe and exe.read_bytes() == b"new" and web("update_poll")[1]["state"] == "restarting"

    def broken(*a, **k):
        raise _updates.UpdateError("체크섬이 다릅니다")
    api.restart_to = None
    monkeypatch.setattr(api.updates, "download", broken)
    web("update_start")
    for _ in range(100):
        if api.update["state"] == "error":
            break
        _threading.Event().wait(0.02)
    assert api.update["error"] == "체크섬이 다릅니다" and api.restart_to is None


# ---------------------------------------------------------------- 회의록 손글씨와 정리

from datetime import date as _date

from worknote import organize as _organize


def test_organize_rules():
    r = _organize.organize_text(
        "안건 1: 내년 예산\n- 부서별 요구액 검토\n결정: 상반기 60% 집행\n→ 설명회 개최\n"
        "할 일: 초안 작성 @김민수 12/24까지\n□ 장소 섭외 (이영희) ~2027-01-10\nTODO: 공유\n기타 의견", _date(2026, 12, 21))
    assert r["agenda"] == ["내년 예산"] and r["decisions"] == ["상반기 60% 집행", "설명회 개최"]
    assert r["actions"] == [{"task": "초안 작성", "owner": "김민수", "due": "2026-12-24"},
                            {"task": "장소 섭외", "owner": "이영희", "due": "2027-01-10"},
                            {"task": "공유", "owner": "", "due": ""}]
    assert r["content"] == "- 부서별 요구액 검토\n기타 의견"
    assert _organize.organize_text("할 일: 보고 1월 5일까지", _date(2026, 12, 21))["actions"][0]["due"] == "2027-01-05"     # 지난 달이면 내년
    assert _organize.organize_text("할 일: 보고 13/45까지", _date(2026, 12, 21))["actions"][0]["due"] == ""                 # 없는 날짜
    plain = _organize.organize_text("그냥 메모\n두 줄")
    assert plain["content"] == "그냥 메모\n두 줄" and not plain["actions"] and not plain["decisions"]


def test_ink_is_saved_apart_and_removed_with_meeting(store):
    m = store.add("meetings", title="손글씨 회의")
    data = json.dumps({"v": 1, "pages": [[{"c": "#000", "w": 3, "p": [1, 2, .5]}], []]})
    store.set_ink(m, data)
    assert store.ink(m) == data and store.ink_pages() == {m: 2}
    assert "손글씨 메모 2쪽" in store.meeting_text(m)
    store.purge_empty()
    assert store.get("meetings", m) is not None                    # 손글씨만 있는 회의록은 빈 것이 아니다
    store.delete("meetings", m)
    assert store.ink(m) == "" and store.ink_pages() == {}


def test_api_ink_and_organize(web, store):
    m = web("add", {"table": "meetings", "values": {"title": "손글씨"}})[1]
    page = [{"c": "#17202E", "w": 3.4, "p": [10, 20, .5, 30, 40, .6]}]
    status, r = web("ink_set", {"id": m["id"], "data": json.dumps({"v": 1, "pages": [page, page]})})
    assert status == 200 and r["pages"] == 2
    assert web("boot")[1]["ink_pages"] == {str(m["id"]): 2}
    assert json.loads(web("ink_get", {"id": m["id"]})[1]["data"])["pages"] == [page, page]
    assert web("ink_set", {"id": m["id"], "data": json.dumps({"pages": [[], []]})})[1]["pages"] == 0      # 다 지우면 없앤다
    assert store.ink(m["id"]) == ""
    assert web("ink_set", {"id": m["id"], "data": "not json"})[0] == 400
    assert web("ink_set", {"id": 999, "data": json.dumps({"pages": [page]})})[0] == 400
    r = web("organize", {"text": "결정: 확정\n할 일: 보고 @홍길동"})[1]
    assert r["decisions"] == ["확정"] and r["actions"][0]["owner"] == "홍길동"


def test_ai_key_is_kept_out_of_the_data_file(web, store, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert web("ai_status")[1]["has_key"] is False
    assert web("ai_key", {"key": "has space"})[0] == 400
    assert web("ai_key", {"key": "sk-ant-test-key"})[1]["has_key"] is True
    assert "sk-ant-test-key" in (tmp_path / "home" / "ai.json").read_text("utf-8")
    assert "sk-ant" not in json.dumps(web("boot")[1])
    assert web("ai_key", {"key": ""})[1]["has_key"] is False and not (tmp_path / "home" / "ai.json").exists()
    assert web("ai_organize", {"images": [], "fields": {}})[0] == 400                        # 보낼 것이 없음


class _FakeMessages:
    def __init__(self, reply, seen):
        self.reply, self.seen = reply, seen

    def create(self, **kw):
        self.seen.append(kw)
        if isinstance(self.reply, Exception):
            raise self.reply
        import types
        text, stop = self.reply
        return types.SimpleNamespace(stop_reason=stop, content=[types.SimpleNamespace(type="text", text=text)])


def _fake_client(monkeypatch, reply):
    anthropic = pytest.importorskip("anthropic")
    import types
    seen = []

    def make(api_key=None, **_):
        seen.append({"api_key": api_key})
        return types.SimpleNamespace(beta=types.SimpleNamespace(messages=_FakeMessages(reply, seen)))
    monkeypatch.setattr(anthropic, "Anthropic", make)
    return seen


def test_ai_organize_sends_pages_and_cleans_reply(monkeypatch):
    import base64
    png = "data:image/png;base64," + base64.b64encode(_png(10, 10)).decode()
    reply = json.dumps({"agenda": ["예산"], "content": "내용", "decisions": ["확정", " "],
                        "actions": [{"task": "보고", "owner": "김", "due": "12/24"}, {"task": " ", "owner": "", "due": ""}], "unclear": []})
    seen = _fake_client(monkeypatch, (reply, "end_turn"))
    r = _organize.ai_organize([png, png], {"title": "주간 회의", "content": "적은 글"}, "sk-ant-x", _date(2026, 12, 21))
    assert r == {"agenda": ["예산"], "content": "내용", "decisions": ["확정"],
                 "actions": [{"task": "보고", "owner": "김", "due": ""}], "unclear": [], "source": "ai"}
    call = seen[1]
    assert seen[0]["api_key"] == "sk-ant-x" and call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    parts = call["messages"][0]["content"]
    assert [p["type"] for p in parts].count("image") == 2 and "적은 글" in parts[-1]["text"] and "2026-12-21" in parts[-1]["text"]
    assert call["output_config"]["format"]["schema"]["required"] == ["agenda", "content", "decisions", "actions", "unclear"]


def test_ai_organize_errors_are_friendly(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    _fake_client(monkeypatch, ("{}", "refusal"))
    with pytest.raises(_organize.OrganizeError, match="규칙으로"):
        _organize.ai_organize([], {"content": "글"}, "k")
    _fake_client(monkeypatch, ("not json", "end_turn"))
    with pytest.raises(_organize.OrganizeError, match="읽지 못했"):
        _organize.ai_organize([], {"content": "글"}, "k")
    import httpx2
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    _fake_client(monkeypatch, anthropic.APIConnectionError(request=request))
    with pytest.raises(_organize.OrganizeError, match="인터넷"):
        _organize.ai_organize([], {"content": "글"}, "k")
    _fake_client(monkeypatch, anthropic.AuthenticationError("bad", response=httpx2.Response(401, request=request), body=None))
    with pytest.raises(_organize.OrganizeError, match="키가 맞지"):
        _organize.ai_organize([], {"content": "글"}, "k")
    with pytest.raises(_organize.OrganizeError, match="그림"):
        _organize.ai_organize(["data:image/png;base64,AAAA"], {}, "k")


# ---------------------------------------------------------------- 휴대폰판과 주고받기 (옮기기 파일)

def _move(tables, inks=None):
    return {"app": "worknote", "v": 1, "exported": "2026-12-21 10:00:00", "tables": tables, "inks": inks or {}}


def test_export_and_merge_round_trip(tmp_path):
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    try:
        mid = a.add("meetings", title="현장 점검", content="결정: 3월")
        a.add("actions", meeting_id=mid, task="점검표 정리", owner="박서연")
        a.add("notes", title="", body="휴대폰 메모")
        a.set_ink(mid, json.dumps({"v": 1, "pages": [[{"c": "#000", "w": 2, "p": [1, 2, .5]}]]}))
        data = json.loads(json.dumps(a.export_data()))              # 파일로 갔다 오는 것과 같게
        assert data["app"] == "worknote" and len(data["tables"]["meetings"]) == 1 and str(mid) in data["inks"]
        assert b.merge_data(data) == {"added": 3, "updated": 0, "deleted": 0}
        bm = b.all("meetings")[0]
        assert b.all("actions")[0]["meeting_id"] == bm["id"] and b.ink_pages() == {bm["id"]: 1}
        assert b.merge_data(data) == {"added": 0, "updated": 0, "deleted": 0}      # 같은 파일을 또 합쳐도 그대로
        # 받은 쪽에서 고친 것이 더 새것이면 남는다, 보낸 쪽이 더 새것이면 바뀐다
        b.db.execute("UPDATE meetings SET place = '2층', updated = '2999-01-01 00:00:00' WHERE id = ?", [bm["id"]])
        b.db.commit()
        assert b.merge_data(data)["updated"] == 0 and b.get("meetings", bm["id"])["place"] == "2층"
        back = json.loads(json.dumps(b.export_data()))
        assert a.merge_data(back) == {"added": 0, "updated": 1, "deleted": 0} and a.get("meetings", mid)["place"] == "2층"
    finally:
        a.close(), b.close()


def test_merge_keeps_items_made_in_the_same_second_apart(store):
    stamp = "2026-12-01 09:00:00"
    rows = [{"id": i, "title": t, "body": "", "pinned": 0, "color": "", "created": stamp, "updated": stamp}
            for i, t in ((1, "가"), (2, "나"), (3, "다"))]
    assert store.merge_data(_move({"notes": rows}))["added"] == 3
    assert sorted(n["title"] for n in store.all("notes")) == ["가", "나", "다"]
    assert store.merge_data(_move({"notes": rows}))["added"] == 0
    # 그때 만든 것이 하나뿐이면 이름을 고쳤어도 같은 항목으로 본다
    one = [{"id": 9, "name": "홍길동", "created": "2026-12-02 09:00:00", "updated": "2026-12-02 09:00:00"}]
    store.merge_data(_move({"contacts": one}))
    renamed = [{**one[0], "name": "홍길동 과장", "updated": "2026-12-03 09:00:00"}]
    assert store.merge_data(_move({"contacts": renamed})) == {"added": 0, "updated": 1, "deleted": 0}
    assert [c["name"] for c in store.all("contacts")] == ["홍길동 과장"]


def test_stickies_become_notes(tmp_path):
    """1.12 이하의 쪽지: 자료 파일, 백업, 옛 버전에서 온 옮기기 파일이 모두 메모로 이어진다."""
    old = tmp_path / "old.db"
    s = Store(old)
    s.add("notes", title="메모", body="")
    s.add("stickies", body="3시 전화", color="pink"), s.add("stickies", body="  ")
    s.db.execute("INSERT INTO gone (uid, tbl, deleted) VALUES ('0123456789abcdef', 'stickies', '2026-12-01 09:00:00')")
    s.db.commit()
    before = next(dict(r) for r in s.all("stickies") if r["body"].strip())
    s.close()
    s, b = Store(old), Store(tmp_path / "b.db")
    try:
        assert s.all("stickies") == [] and sorted(n["body"] for n in s.all("notes")) == ["", "3시 전화"]
        got = next(n for n in s.all("notes") if n["body"])
        assert got["title"] == "" and all(got[k] == before[k] for k in ("uid", "color", "created", "updated"))
        assert [tuple(r) for r in s.db.execute("SELECT tbl FROM gone")] == [("notes",)]
        assert list(s.backup_dir().glob("쪽지 합치기 전_*.db"))
        # 옛 버전이 만든 옮기기 파일
        row = {"id": 1, "body": "택배 찾기", "color": "green", "created": "2026-12-01 08:00:00", "updated": "2026-12-01 08:00:00", "uid": "00112233445566ff"}
        assert b.merge_data(_move({"stickies": [row]}))["added"] == 1 and b.all("stickies") == []
        note = b.all("notes")[0]
        b.db.execute("UPDATE notes SET title = '심부름', pinned = 1 WHERE id = ?", [note["id"]])
        b.db.commit()
        again = b.merge_data(_move({"stickies": [{**row, "body": "택배 두 개", "updated": "2999-01-01 00:00:00"}]}))
        note = b.get("notes", note["id"])
        assert again == {"added": 0, "updated": 1, "deleted": 0} and (note["title"], note["pinned"], note["body"]) == ("심부름", 1, "택배 두 개")
        gone = {**_move({}), "gone": [{"uid": row["uid"], "table": "stickies", "deleted": "2999-02-01 00:00:00"}]}
        assert b.merge_data(gone)["deleted"] == 1 and b.all("notes") == []
    finally:
        s.close(), b.close()


def test_merge_rejects_other_files_and_skips_orphans(store):
    for bad in ({}, {"app": "other", "tables": {}}, {"app": "worknote", "tables": []}, []):
        with pytest.raises(ValueError):
            store.merge_data(bad)
    got = store.merge_data(_move({"actions": [{"id": 1, "meeting_id": 77, "task": "주인 없는 할 일"}],
                                  "notes": [{"id": 1, "title": "x", "pinned": "많이"}]},   # 숫자 칸에 글자 → 0
                                 inks={"55": "{}"}))
    assert got == {"added": 1, "updated": 0, "deleted": 0} and store.all("actions") == [] and store.all("notes")[0]["pinned"] == 0


def test_merge_over_http_backs_up_first(web, store, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    store.add("notes", title="원래 있던 메모", body="")
    assert web("merge", raw=b"not json")[0] == 400
    assert web("merge", raw=json.dumps({"app": "x"}).encode())[0] == 400
    move = _move({"notes": [{"id": 1, "title": "휴대폰에서", "created": "2026-12-01 08:00:00", "updated": "2026-12-01 08:00:00"}]})
    status, r = web("merge", raw=b"\xef\xbb\xbf" + json.dumps(move, ensure_ascii=False).encode())
    assert status == 200 and r["result"] == {"added": 1, "updated": 0, "deleted": 0}
    folder = store.backup_dir()
    assert folder is not None and len(list(folder.glob("합치기 전_*.db"))) == 1
    status, body, headers = get(f"{web.base}/download/move.json?t={web.api.token}")
    data = json.loads(body)
    assert status == 200 and {n["title"] for n in data["tables"]["notes"]} == {"원래 있던 메모", "휴대폰에서"}
    assert "%EC%98%AE%EA%B8%B0%EA%B8%B0" in headers["Content-Disposition"] or "옮기기" in headers["Content-Disposition"]


def test_mobile_build(tmp_path):
    pytest.importorskip("PIL")
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_mobile", Path(__file__).resolve().parent.parent / "tools" / "build_mobile.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.build(tmp_path / "site")
    html = (out / "index.html").read_text("utf-8")
    assert 'content="local"' in html and html.index("local.js") < html.index("ink.js") < html.index("app.js")
    assert 'id="backup"' not in html and 'id="restore"' not in html and "__TOKEN__" not in html
    assert "Content-Security-Policy" in html and 'rel="manifest"' in html
    from worknote import __version__
    assert f"'{__version__}'" in (out / "local.js").read_text("utf-8")
    manifest = json.loads((out / "manifest.webmanifest").read_text("utf-8"))
    for icon in manifest["icons"]:
        assert (out / icon["src"]).is_file()
    sw = (out / "sw.js").read_text("utf-8")
    cached = json.loads(sw.split("const FILES = ", 1)[1].split(";\n", 1)[0])
    assert all((out / f).is_file() for f in cached if f != "./") and __version__ in sw


def test_office_tools():
    """사무 도구: 셈법 시험(node)과, 공개 저장소에 특정 기관 이름이 섞이지 않았는지."""
    root = Path(__file__).resolve().parent.parent
    index = (root / "worknote" / "web" / "index.html").read_text("utf-8")
    assert index.index("office.js") < index.index("officepage.js") < index.index("writing.js") < index.index("writepage.js") < index.index("people.js") < index.index("costs.js") < index.index("costpage.js") < index.index("receiptpage.js") < index.index('"app.js"')
    tests = sorted((root / "tests" / "js").glob("*.test.mjs"))
    pages = [root / "worknote" / "web" / f"{n}.js" for n in ("office", "officepage", "writing", "writepage", "excelpage", "repeat", "people", "costs", "costpage", "receipts", "receiptpage", "explorer", "duplicatespage", "quick", "drophub")]
    assert len(tests) >= 4
    for path in [*pages, *tests, root / "worknote" / "receipts.py", root / "worknote" / "sheets.py", root / "worknote" / "tolls.py", root / "worknote" / "moving.py", root / "worknote" / "hangul.py", root / "worknote" / "hangulcom.py"]:
        assert not re.search(r"koat|농업기술진흥|농진원", path.read_text("utf-8"), re.I), path.name
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node 가 없어 셈법 시험은 건너뜁니다")
    # 화면의 스크립트는 한 이름 공간을 쓴다. 이어 붙여 읽어 보면 겹친 이름이 드러난다
    joined = "\n;\n".join((root / "worknote" / "web" / n).read_text("utf-8") for n in re.findall(r'<script src="([^"]+)"', index))
    done = subprocess.run([node, "--check", "-"], input=joined.encode(), capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-2000:]
    done = subprocess.run([node, "--test", *map(str, tests)], cwd=root, capture_output=True, timeout=300)
    assert done.returncode == 0, done.stdout.decode("utf-8", "replace")[-4000:]


def test_organize_does_not_mistake_numbers_or_headings():
    today = _date(2026, 12, 22)
    r = _organize.organize_text("결정:\n- 60% 집행\n할 일: 예산 1.5억 확보\n할 일: 담당자 회의 준비\n□ 초안 1.9까지 담당 김민수\n남은 이야기", today)
    assert r["actions"] == [{"task": "예산 1.5억 확보", "owner": "", "due": ""}, {"task": "담당자 회의 준비", "owner": "", "due": ""},
                            {"task": "초안", "owner": "김민수", "due": "2027-01-09"}]
    assert r["content"] == "결정:\n- 60% 집행\n남은 이야기" and r["decisions"] == []      # 제목만 있는 줄은 버리지 않는다
    assert r["lines"] == {"agenda": [], "decisions": [], "actions": [2, 3, 4]}


def test_merge_accepts_files_larger_than_other_uploads(web):
    big = _move({"notes": [{"id": 1, "title": "큰 메모", "body": "가" * (7 * 1024 * 1024)}]})
    raw = json.dumps(big, ensure_ascii=False).encode()
    assert len(raw) > 20 * 1024 * 1024
    assert web("merge", raw=raw)[1]["result"]["added"] == 1


# ---------------------------------------------------------------- 지운 항목 반영 (번호 uid, gone)

def _tick(monkeypatch):
    """부를 때마다 1초씩 가는 시계 (같은 초에 겹치지 않게)."""
    import worknote.store as mod
    count = [0]

    def fake():
        count[0] += 1
        return f"2026-12-22 {9 + count[0] // 3600:02d}:{count[0] // 60 % 60:02d}:{count[0] % 60:02d}"
    monkeypatch.setattr(mod, "now", fake)


def _send(a, b):
    return b.merge_data(json.loads(json.dumps(a.export_data())))


def test_merge_carries_deletions_both_ways(tmp_path, monkeypatch):
    _tick(monkeypatch)
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    try:
        keep, drop = a.add("notes", title="남길 메모"), a.add("notes", title="지울 메모")
        mid = a.add("meetings", title="지울 회의")
        a.add("actions", meeting_id=mid, task="딸린 할 일")
        a.set_ink(mid, '{"v":1,"pages":[[{"p":[1,1,1]}]]}')
        assert _send(a, b)["added"] == 4
        a.delete("notes", drop), a.delete("meetings", mid)
        old_file = json.loads(json.dumps(b.export_data()))
        assert _send(a, b) == {"added": 0, "updated": 0, "deleted": 2}
        assert [n["title"] for n in b.all("notes")] == ["남길 메모"] and not b.all("meetings") and not b.all("actions") and not b.ink_pages()
        assert b.merge_data(old_file) == {"added": 0, "updated": 0, "deleted": 0}         # 지우기 전에 만든 파일을 합쳐도 되살아나지 않는다
        assert "지울" not in json.dumps(b.export_data(), ensure_ascii=False)               # 지운 기록에 내용은 남지 않는다
        # 지운 뒤 다른 쪽에서 고친 것은 남긴다 (회의록은 딸린 할 일만 고쳐도)
        m2 = a.add("meetings", title="고친 회의")
        a.add("actions", meeting_id=m2, task="표 만들기")
        _send(a, b)
        a.delete("meetings", m2), a.delete("notes", keep)
        b.update("actions", b.all("actions")[0]["id"], done=1)
        assert _send(a, b) == {"added": 0, "updated": 0, "deleted": 1}
        assert _send(b, a) == {"added": 2, "updated": 0, "deleted": 0}
        assert [m["title"] for m in a.all("meetings")] == ["고친 회의"] and a.all("actions")[0]["done"] == 1
        assert _send(a, b) == _send(b, a) == {"added": 0, "updated": 0, "deleted": 0}
    finally:
        a.close(), b.close()


def test_merge_handwriting_cleared_and_blank_items(tmp_path, monkeypatch):
    _tick(monkeypatch)
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    ink = '{"v":1,"pages":[[{"p":[1,1,1]}]]}'
    try:
        mid, nid = a.add("meetings", title="회의"), a.add("notes", title="비울 메모")
        a.set_ink(mid, ink)
        _send(a, b)
        a.set_ink(mid, "")
        a.update("notes", nid, title="")
        a.purge_empty()
        assert _send(b, a)["added"] == 0 and a.ink_pages() == {} and a.all("notes") == []
        _send(a, b)
        assert b.ink_pages() == {} and b.all("notes") == []
        bm = b.all("meetings")[0]["id"]
        b.set_ink(bm, ink)
        a.update("meetings", mid, place="3층")                      # 한쪽은 손글씨, 한쪽은 글을 고쳤다: 둘 다 남는다
        _send(b, a), _send(a, b)
        for s in (a, b):
            assert len(s.ink_pages()) == 1 and s.all("meetings")[0]["place"] == "3층"
    finally:
        a.close(), b.close()


def test_restore_brings_deleted_items_back_for_other_devices_too(tmp_path, monkeypatch):
    _tick(monkeypatch)
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    try:
        nid = a.add("notes", title="실수로 지움")
        _send(a, b)
        a.backup(tmp_path / "copy.db")
        a.delete("notes", nid)
        _send(a, b)
        assert b.all("notes") == []
        a.restore((tmp_path / "copy.db").read_bytes())
        assert _send(b, a)["deleted"] == 0 and len(a.all("notes")) == 1
        assert _send(a, b)["added"] == 1
    finally:
        a.close(), b.close()


def test_old_data_gets_numbers_and_still_matches(tmp_path):
    import sqlite3
    paths = [tmp_path / "a.db", tmp_path / "b.db"]
    for p in paths:                                                 # 1.6 에서 이미 주고받아 양쪽에 있는, 번호가 없는 항목
        s = Store(p)
        s.add("notes", title="예전 메모")
        s.close()
        db = sqlite3.connect(p)
        db.execute("UPDATE notes SET uid = '', created = '2026-12-01 09:00:00', updated = '2026-12-01 09:00:00'")
        db.commit(), db.close()
    a, b = (Store(p) for p in paths)
    try:
        assert a.all("notes")[0]["uid"].startswith("old-") and a.all("notes")[0]["uid"] != b.all("notes")[0]["uid"]
        assert _send(a, b)["added"] == 0 and _send(b, a)["added"] == 0
        assert a.all("notes")[0]["uid"] == b.all("notes")[0]["uid"]
        a.delete("notes", a.all("notes")[0]["id"])
        assert _send(a, b)["deleted"] == 1
        assert a.all("notes", "old-") == []
    finally:
        a.close(), b.close()


def test_merge_ignores_broken_numbers_and_sealed_files(store):
    nid = store.add("notes", title="그대로")
    bad = _move({"notes": [{"id": 1, "title": "가", "uid": "<b>"}, {"id": 2, "title": "나", "uid": "abc"}, {"id": 3, "title": "다", "uid": "abc"}]})
    bad["gone"] = [None, 3, {"uid": 5}, {"uid": "x", "table": "settings", "deleted": "2999"}, {"uid": store.get("notes", nid)["uid"], "table": "notes"}]
    assert store.merge_data(bad) == {"added": 3, "updated": 0, "deleted": 0}
    assert len({n["uid"] for n in store.all("notes")}) == 4
    with pytest.raises(ValueError, match="암호"):
        store.merge_data({"app": "worknote", "v": 2, "enc": {"alg": "x"}, "data": ""})


# ---------------------------------------------------------------- 기업조회

from worknote import company as _company


def _corp(name, crno, bzno, when, **more):
    return {"corpNm": name, "crno": crno, "bzno": bzno, "enpRprFnm": "홍길동", "enpBsadr": "서울특별시 중구", "enpDtadr": "1층", "enpEstbDt": "20010203",
            "enpEmpeCnt": "12", "fssCorpChgDtm": when, **more}


def _fake_portal(monkeypatch, corps=(), states=None, fail=None):
    """공공데이터포털 흉내. 보낸 요청을 모아 돌려준다."""
    sent = []

    def fake(request):
        sent.append((request.full_url, request.data))
        if fail:
            raise fail
        if "nts-businessman" in request.full_url:
            data = [{"b_no": n, "b_stt": "", "tax_type": "국세청에 등록되지 않은 사업자등록번호입니다."} | (states or {}).get(n, {}) for n in json.loads(request.data)["b_no"]]
            return json.dumps({"status_code": "OK", "data": data}).encode()
        items = {"item": list(corps)} if corps else ""
        return json.dumps({"response": {"header": {"resultCode": "00"}, "body": {"items": items}}}).encode()
    monkeypatch.setattr(_company, "_open", fake)
    return sent


def test_company_numbers():
    assert _company.valid_number("1248100998") and not _company.valid_number("1248100999") and not _company.valid_number("124810099")
    assert _company.find_numbers("A 124-81-00998, 2208162517\n124-81-00998 전화 010-1234-5678 법인 130111-0006246") == ["1248100998", "2208162517"]


def test_company_lookup_by_name_and_number(monkeypatch):
    corps = [_corp("가나전자(주)", "1101110000011", "1248100998", "20200101"), _corp("가나전자(주)", "1101110000011", "1248100998", "20240101", enpRprFnm="김새로"),
             _corp("가나", "1101110000022", "2208162517", "20200101")]
    sent = _fake_portal(monkeypatch, corps, {"1248100998": {"b_stt": "계속사업자", "tax_type": "부가가치세 일반과세자"}, "2208162517": {"b_stt": "폐업자", "end_dt": "20230501"}})
    r = _company.lookup("가나", "k+/=")
    assert [i["name"] for i in r["items"]] == ["가나", "가나전자(주)"] and r["items"][1]["ceo"] == "김새로"     # 법인마다 가장 새것, 이름이 똑같은 것 먼저
    assert r["items"][0]["state"] == "폐업자" and r["items"][0]["closed"] == "2023-05-01" and r["items"][1]["founded"] == "2001-02-03"
    assert "serviceKey=k%2B%2F%3D" in sent[0][0]
    r = _company.lookup("124-81-00998", "k")
    assert len(r["items"]) == 1 and r["items"][0]["name"] == "가나전자(주)" and r["items"][0]["state"] == "계속사업자"
    r = _company.lookup("1248100998 2208162517 124-81-00999", "k")
    assert [i["state"] for i in r["items"]] == ["계속사업자", "폐업자", ""] and [i["valid"] for i in r["items"]] == [True, True, False]
    # 번호 거르기가 듣지 않아 엉뚱한 회사가 와도 섞지 않는다
    _fake_portal(monkeypatch, corps[2:], {})
    r = _company.lookup("124-81-00998", "k")
    assert r["items"][0]["name"] == "" and r["items"][0]["state"] == "미등록"


def test_company_errors_and_key(monkeypatch, tmp_path):
    import urllib.error
    from io import BytesIO
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path))
    _company.save_key("ab%2Bcd%3D%3D")
    assert _company.saved_key() == "ab+cd=="
    _company.save_key("ab+cd==")
    assert _company.saved_key() == "ab+cd=="
    sent = _fake_portal(monkeypatch)
    assert _company.lookup("가나전자", "")["need_key"] and _company.lookup("1248100998", "")["need_key"] and not _company.lookup("1248100999", "")["need_key"]
    assert sent == []                                                # 키가 없으면 아무것도 보내지 않는다
    for text in ("가", "12345"):
        with pytest.raises(_company.CompanyError):
            _company.lookup(text, "k")
    for fail, word in ((urllib.error.HTTPError("https://x?serviceKey=SECRET", 401, "no", {}, BytesIO(b'{"code":-4,"msg":"x"}')), "인증키"),
                       (urllib.error.URLError("down"), "인터넷"), (TimeoutError(), "답하지"),
                       (urllib.error.HTTPError("https://x?serviceKey=SECRET", 500, "no", {}, BytesIO(b"")), "500")):
        _fake_portal(monkeypatch, fail=fail)
        with pytest.raises(_company.CompanyError, match=word) as e:
            _company.lookup("가나전자", "SECRET")
        assert "SECRET" not in str(e.value)
        if not isinstance(fail, urllib.error.HTTPError):
            note = _company.lookup("1248100998", "SECRET")            # 번호 조회는 안 되는 까닭만 알리고 번호는 보여 준다
            assert note["items"][0]["valid"] and note["notes"]
    monkeypatch.setattr(_company, "_open", lambda r: b"<OpenAPI_ServiceResponse><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></OpenAPI_ServiceResponse>")
    with pytest.raises(_company.CompanyError, match="활용신청"):
        _company.lookup("가나전자", "k")


def test_company_api(web, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKNOTE_HOME", str(tmp_path / "home"))
    opened = []
    web.api.web_opener = opened.append
    assert web("company_status", {})[1] == {"has_key": False}
    assert web("company_key", {"key": "짧은 키"})[0] == 400
    assert web("company_key", {"key": "a" * 40})[1] == {"has_key": True}
    assert "a" * 40 not in json.dumps(web("boot", {})[1])              # 키는 화면으로 다시 보내지 않는다
    assert web("company_page", {"which": "http://evil"})[0] == 400 and web("company_page", {"which": "status"})[0] == 200
    assert opened == [_company.KEY_PAGES["status"]]
    _fake_portal(monkeypatch, [_corp("가나", "1", "1248100998", "2")], {"1248100998": {"b_stt": "휴업자"}})
    assert web("company_lookup", {"text": "가나"})[1]["items"][0]["state"] == "휴업자"


def test_app_icons():
    root = Path(__file__).resolve().parent.parent / "worknote"
    assert (root / "icon.ico").read_bytes()[:4] == b"\0\0\1\0"
    for name in ("icon-32.png", "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
        assert (root / "web" / name).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_restart_after_update_does_not_inherit_the_old_temp_folder(tmp_path, monkeypatch):
    """업데이트 뒤 새 exe 가 앞 프로그램의 임시 폴더(곧 지워진다)를 물려받으면 화면이 빈다."""
    import worknote_app
    from worknote import updates

    calls = []
    monkeypatch.setattr("subprocess.Popen", lambda args, **kw: calls.append((args, kw)))
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "old")
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "WorkNote.exe")
    updates.launch(tmp_path / "WorkNote.exe")
    monkeypatch.setattr("sys.argv", ["WorkNote.exe", "--after-update"])
    assert worknote_app.restart_clean() is False                         # 파이썬으로 실행 중이면 그대로
    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert worknote_app.restart_clean() is True                          # 옛 버전이 켰다: 깨끗하게 다시
    for args, kw in calls:
        assert args[1:] == ["--after-update", "--clean"]
        assert kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1" and not [k for k in kw["env"] if k.startswith("_PYI_")]
    assert len(calls) == 2
    monkeypatch.setattr("sys.argv", ["WorkNote.exe", "--after-update", "--clean"])
    assert worknote_app.restart_clean() is False and len(calls) == 2     # 끝없이 다시 켜지 않는다


def test_missing_screen_files_are_explained(web, tmp_path, monkeypatch):
    import urllib.error
    import urllib.request

    from worknote import server as server_module

    monkeypatch.setattr(server_module, "WEB", tmp_path / "지워진 폴더")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(f"{web.base}/?t={web.api.token}", timeout=5)
    assert e.value.code == 500 and "다시 실행" in e.value.read().decode("utf-8")
    assert web.api.bye_at is not None                                    # 곧 끝나서 다시 켤 수 있다


def test_closing_one_of_two_windows_keeps_program(web):
    """두 번 실행해 창이 둘일 때 하나만 닫으면 계속 켜 두고, 마지막 창까지 닫으면 끝낸다."""
    def call(name, window, body=None):
        request = urllib.request.Request(f"{web.base}/api/{name}?t={web.api.token}", data=json.dumps(body or {}).encode(), headers={"X-Window": window})
        assert urllib.request.urlopen(request, timeout=5).status == 200

    call("ping", "a"), call("ping", "b")
    call("bye", "", {"window": "b"})
    assert web.api.bye_at is None
    call("bye", "", {"window": "a"})
    assert web.api.bye_at is not None
    call("counts" if hasattr(web.api, "do_counts") else "update_poll", "a")               # 닫히며 보낸 저장이 늦게 와도 끝낸다
    assert web.api.bye_at is not None
    call("ping", "a")                                                                    # 뒤로 가기로 되살아난 창
    assert web.api.bye_at is None
    web.api.windows["b"] = 0 - 1e6                                                       # 소식이 끊긴 지 오래된 창은 세지 않는다
    call("bye", "", {"window": "a"})
    assert web.api.bye_at is not None


def test_big_backup_can_be_restored(web):
    from worknote import server

    assert server.MAX_RESTORE > 500 * 1024 * 1024
    web.api.store.add("notes", title="큰 자료", body="가" * (8 * 1024 * 1024))
    status, data, _ = get(f"{web.base}/download/backup.db?t={web.api.token}", timeout=60)      # 디스크가 느린 빌드 컴퓨터에서는 수십 MB 를 쓰는 데 오래 걸린다
    assert status == 200 and len(data) > server.MAX_BODY
    request = urllib.request.Request(f"{web.base}/api/restore", data=data, headers={"X-Token": web.api.token})
    assert urllib.request.urlopen(request, timeout=30).status == 200


def test_vcard_quoted_printable(store):
    """안드로이드가 내보내는 vCard 2.1. 긴 값은 줄 끝에 = 를 두고 나눠 적는다."""
    import quopri

    def qp(text, encoding="utf-8"):
        return "".join(f"={b:02X}" for b in text.encode(encoding))

    org = qp("한국농업회사")
    data = ("BEGIN:VCARD\r\nVERSION:2.1\r\n"
            f"N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:{qp('홍')};{qp('길동')};;;\r\nFN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:{qp('홍길동')}\r\n"
            f"TEL;CELL:010-1111-2222\r\nORG;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:{org[:30]}=\r\n{org[30:]}\r\nEND:VCARD\r\n"
            f"BEGIN:VCARD\r\nVERSION:2.1\r\nFN;CHARSET=KS_C_5601-1987;ENCODING=QUOTED-PRINTABLE:{qp('김영희', 'cp949')}\r\nTEL;CELL:010-3333-4444\r\nEND:VCARD\r\n")
    assert quopri.decodestring(qp("홍").encode()).decode() == "홍"
    assert store.import_contacts(data.encode())[0] == 2
    people = {c["name"]: c for c in store.all("contacts")}
    assert set(people) == {"홍길동", "김영희"} and people["홍길동"]["org"] == "한국농업회사"


def test_running_instance_ignores_proxy(web, monkeypatch):
    """회사 프록시가 잡힌 PC 에서도 이미 켜진 서무비서를 찾는다."""
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False), monkeypatch.delenv("NO_PROXY", raising=False)
    folder = launcher.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "running.json").write_text(json.dumps({"port": int(web.base.rsplit(":", 1)[1]), "token": web.api.token}), encoding="utf-8")
    assert launcher._running_instance()


def test_doc_job_waits_for_update(web, tmp_path):
    from worknote.server import ApiError

    web.api.update = {"state": "downloading"}
    with pytest.raises(ApiError, match="업데이트하는 중"):
        web.api.do_doc_start({"tool": "shrink", "paths": [str(tmp_path / "a.hwpx")]})


DUE_CASES = [("3/4분기 실적 정리", "3/4분기 실적 정리", "", ""), ("예산 1/2 감액안 작성", "예산 1/2 감액안 작성", "", ""),
             ("보고서 제출 12/24(목)까지", "보고서 제출", "2026-12-24", ""), ("12월 24일(목)까지 제출 @김민수", "제출", "2026-12-24", "김민수"),
             ("12/24 보고서 제출", "보고서 제출", "2026-12-24", ""), ("자료 취합 12/24, 담당 김민수", "자료 취합", "2026-12-24", "김민수"),
             ("자료 취합 ~12/24 이후 공유", "자료 취합 이후 공유", "2026-12-24", ""), ("안건 정리 (초안)", "안건 정리 (초안)", "", ""),
             ("안건 정리 (김민수)", "안건 정리", "", "김민수")]


def test_due_is_not_fraction_or_quarter():
    for line, task, due, owner in DUE_CASES:
        got = _organize.organize_text(f"할 일: {line}", _date(2026, 12, 21))["actions"][0]
        assert (got["task"], got["due"], got["owner"]) == (task, due, owner), line


def test_screens_never_show_the_word_null():
    """replaceChildren 은 null 을 글자로 넣는다. 화면을 바꿀 때는 null 을 걸러 주는 fill 을 쓴다."""
    import re

    web = Path(__file__).parent.parent / "worknote/web"
    for page in web.glob("*.js"):
        if page.name not in ("ink.js", "local.js"):
            left = [line.strip()[:80] for line in page.read_text(encoding="utf-8").splitlines() if re.search(r"\.replaceChildren\((?!\))", line) and "const fill = " not in line]
            assert not left, (page.name, left)


def test_damaged_documents_say_so(tmp_path):
    """압축 속이 망가진 문서: '프로그램 안의 문제'가 아니라 파일이 망가졌다고 알린다."""
    import zipfile

    from worknote import preview, shrink

    path = tmp_path / "문서.hwpx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", "<a>" + "글자 " * 3000 + "</a>")
    data = bytearray(path.read_bytes())
    at = data.index(b"Contents/section0.xml") + 25
    data[at:at + 20] = b"\xff" * 20
    path.write_bytes(data)
    with pytest.raises(preview.PreviewError, match="망가져"):
        preview.info(str(path))
    with pytest.raises(ValueError, match="손상"):
        shrink.shrink_hwpx(path)


def test_a_healthy_file_is_never_set_aside(tmp_path):
    """디스크가 찼거나 다른 프로그램이 잡고 있을 때, 멀쩡한 자료를 망가졌다고 치우지 않는다."""
    import sqlite3

    from worknote import app as launcher

    store = Store(tmp_path / "worknote.db")
    store.add("notes", title="오늘 메모")
    store.db.execute("ALTER TABLE actions DROP COLUMN repeat")          # 옛 버전의 자료: 켤 때 열을 더하려고 쓴다
    store.close()
    other = sqlite3.connect(tmp_path / "worknote.db")
    other.execute("BEGIN EXCLUSIVE")
    with pytest.raises(sqlite3.OperationalError):
        launcher.open_store(tmp_path)
    other.close()
    assert not list(tmp_path.glob("worknote_망가짐_*"))
    store, notice = launcher.open_store(tmp_path)
    assert notice == "" and [n["title"] for n in store.all("notes")] == ["오늘 메모"]
    store.close()


def test_import_keeps_every_person_and_number(tmp_path):
    store = Store(tmp_path / "a.db")
    assert store.import_contacts("이름,부서,사무실 전화\n김민수,총무팀,02-111-2222\n김민수,재무팀,02-111-3333\n".encode()) == (2, 0)
    assert store.import_contacts("이름,부서,사무실 전화\n김민수,총무팀,02-111-2222\n".encode()) == (0, 1)
    assert store.import_contacts("성,이름,회사\n홍,길동,가나상사\n홍,홍길순,가나상사\n,김가나,가나상사\n".encode()) == (3, 0)
    assert store.import_contacts("이름,소속,전화\n,대표전화,1588-0000\n,번호 없음,\n,,\n".encode()) == (1, 0)
    assert {c["name"] for c in store.all("contacts")} == {"김민수", "홍길동", "홍길순", "김가나", ""}
    card = "BEGIN:VCARD\nFN:{}\n{}\nEND:VCARD\n"
    store.import_contacts((card.format("가", "TEL;WORK:02-111-2222\nTEL;HOME:031-333-4444\nTEL;CELL:010-5555-6666\nEMAIL:a@example.com\nEMAIL:b@example.com")
                           + card.format("나", "TEL;WORK;FAX:02-111-9999\nTEL;WORK;VOICE:02-111-2222\nTEL;CELL:010-5555-7777")
                           + card.format("다", "TEL;CELL:010-1111-2222\nTEL;CELL:010-3333-4444") + card.format("라", "TEL;HOME:031-333-4444")).encode())
    got = {c["name"]: (c["mobile"], c["phone"], c["memo"]) for c in store.all("contacts")}
    assert got["가"] == ("010-5555-6666", "02-111-2222", "집: 031-333-4444\n메일: b@example.com")
    assert got["나"] == ("010-5555-7777", "02-111-2222", "팩스: 02-111-9999")
    assert got["다"] == ("010-1111-2222", "010-3333-4444", "") and got["라"] == ("", "031-333-4444", "")
    store.close()


@pytest.mark.parametrize("text, want", [
    ("02-123-4567(12)", "02-123-4567(12)"), ("02-1234-5678(9)", "02-1234-5678(9)"), ("031-123-4567(8)", "031-123-4567(8)"), ("1588-1234 (5)", "1588-1234 (5)"),
    ("0212345678", "02-1234-5678"), ("(02) 123-4567", "02-123-4567"), ("010 1234 5678", "010-1234-5678"), ("010-12345678", "010-1234-5678"), ("15881234", "1588-1234")])
def test_phone_with_extension_is_left_alone(text, want):
    from worknote.store import format_phone

    assert format_phone(text) == want


def test_moving_while_the_first_index_is_built(tmp_path, monkeypatch):
    """처음 훑는 중에 파일을 옮겨도 나머지 파일의 폴더가 바뀌지 않는다."""
    from worknote import filesearch

    big, dst = tmp_path / "big", tmp_path / "dst"
    big.mkdir(), dst.mkdir()
    for i in range(4):
        (big / f"f{i}.txt").write_text("x")
    (dst / "m.txt").write_text("x")
    index = filesearch.Index()

    def walk(folders, progress=None):
        for i in range(4):
            if i == 2:
                index.moved(str(big / "m.txt"), str(dst / "m.txt"))
            yield f"f{i}.txt", str(big), 1, 0.0, False

    monkeypatch.setattr(filesearch, "walk", walk)
    index.ensure([str(tmp_path)])
    index.wait()
    assert {index.dirs[e[2]] for e in index.entries if e[1].startswith("f")} == {str(big)}
