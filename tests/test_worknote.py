"""업무수첩(worknote)의 저장·찾기 시험. 창은 띄우지 않는다."""

import os
import threading
import time
import zipfile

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
    store.add("stickies")
    shown = store.add("stickies", body="전화")
    store.purge_empty()
    assert [r["id"] for r in store.all("notes")] == [keep]
    assert store.all("contacts") == []
    assert [r["id"] for r in store.all("meetings")] == [with_todo]
    assert [r["id"] for r in store.all("stickies")] == [shown]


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


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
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
