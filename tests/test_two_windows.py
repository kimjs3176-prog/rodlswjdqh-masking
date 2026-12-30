# SPDX-License-Identifier: AGPL-3.0-or-later
"""전체 점검에서 고친 것: 두 창에서 함께 고친 글, 옮긴 파일의 색인, 기한의 연도, 깨진 파일 이름."""

import json
import os
import threading
import urllib.request
from datetime import date

import pytest

from worknote import filesearch, organize
from worknote.server import Api, ApiError, make_server
from worknote.store import COPIES, Store, matches


def test_the_other_window_is_not_overwritten(tmp_path):
    store = Store(tmp_path / "t.db")
    api = Api(store)
    n = api.do_add({"table": "notes", "values": {"title": "회의 준비", "body": "준비"}})

    def save(was, now, **more):
        return api.do_update({"table": "notes", "id": n["id"], "uid": n["uid"], "values": {"body": now}, "before": {"body": was}, **more})

    assert "kept" not in save("준비", "준비\n- A 가 적은 것")
    kept = save("준비", "준비\n- B")["kept"]                      # B 는 A 가 고친 것을 모른다
    assert kept["body"] == "준비\n- A 가 적은 것" and "회의 준비" in kept["title"]
    assert "kept" not in save("준비", "준비\n- B\n- C")            # 저장된 글이 새 글에 그대로 들어 있으면 잃는 것이 없다
    assert "kept" not in api.do_update({"table": "notes", "id": n["id"], "values": {"color": "pink"}, "before": {"color": "blue"}})
    assert len(store.all("notes")) == 2
    with pytest.raises(ApiError, match="다른 창"):
        save("준비", "x", uid="other")
    c = api.do_add({"table": "contacts", "values": {"name": "홍길동", "mobile": "01000001234"}})
    api.do_update({"table": "contacts", "id": c["id"], "values": {"mobile": "01000005678"}, "before": {"mobile": c["mobile"]}})
    r = api.do_update({"table": "contacts", "id": c["id"], "values": {"mobile": "01000009999"}, "before": {"mobile": "01000005678"}})
    assert "kept" not in r                                        # 프로그램이 줄표를 넣은 것은 다른 창에서 고친 것이 아니다


def test_a_repeating_task_is_followed_once(tmp_path):
    api = Api(Store(tmp_path / "t.db"))
    t = api.do_add({"table": "actions", "values": {"task": "주간보고", "repeat": "week:1"}})
    follow = {"table": "actions", "values": {"task": "주간보고", "repeat": "week:1"}, "after": t["id"]}
    api.do_add(follow)
    api.do_update({"table": "actions", "id": t["id"], "values": {"done": 1, "repeat": ""}})
    with pytest.raises(ApiError, match="이미 끝내"):
        api.do_add(follow)


def test_moved_files_stay_in_the_index(tmp_path):
    a, b = tmp_path / "가", tmp_path / "나"
    a.mkdir()
    b.mkdir()
    (a / "출장보고서.txt").write_text("x")
    index = filesearch.Index()
    index.ensure([str(tmp_path)])
    index.wait()
    old, new = str(a / "출장보고서.txt"), str(b / "출장보고서.txt")
    found = lambda: [h["path"] for h in index.find("출장보고서")["hits"]]        # noqa: E731
    for src, dst in ((old, new), (new, old)):
        os.rename(src, dst)
        index.moved(src, dst)
        assert found() == [dst]
        index.ensure([str(tmp_path)], refresh=True)
        index.wait()
        assert found() == [dst]
    index.building = True                                         # 다시 훑는 사이에 옮긴 것
    index._moves = []
    os.rename(old, new)
    index.moved(old, new)
    entries, dirs = [e for e in index.entries if index.dirs[e[2]] != str(b)], list(index.dirs)
    index.entries, index.dirs = entries, dirs
    for path in index._moves:
        index._put(path)
    assert found() == [new]


def test_due_with_a_year():
    for text, due, task in (("2027. 12. 15.까지 결산 보고", "2027-12-15", "결산 보고"), ("2027년 12월 20일까지 정산", "2027-12-20", "정산"),
                            ("2026년 3월 2일까지 제출", "2026-03-02", "제출"), ("2027-01-15까지 회신", "2027-01-15", "회신"), ("1월 5일까지 보고", "2027-01-05", "보고")):
        got = organize.organize_text(f"할 일: {text}", date(2026, 12, 30))["actions"][0]
        assert (got["due"], got["task"]) == (due, task), text


def test_joined_first_sounds():
    assert matches({"name": "감사실"}, "ㄳㅅ") and matches({"name": "홍길동"}, "ㅎㄱㄷ") and not matches({"name": "홍길동"}, "ㄳ")
    assert filesearch.name_matches("출장보고서.hwp", ["ㅊㅈㅂㄳ"])


def test_copies_and_ink(tmp_path):
    store = Store(tmp_path / "t.db")
    store.add("notes", body="x")
    folder = store.backup_dir()
    folder.mkdir(parents=True)
    for i in range(15):
        (folder / f"합치기 전_202601{i + 1:02d}_000000.db").write_bytes(b"x")
    store.keep_copy("합치기 전")
    left = sorted(p.name for p in folder.glob("합치기 전_*.db"))
    assert len(left) == COPIES and "합치기 전_20260101_000000.db" not in left
    m = store.add("meetings", title="회의")
    store.set_ink(m, json.dumps({"pages": [[], []]}))
    assert store.ink_pages() == {m: 2} == store.ink_pages(m) and store.ink_pages(m + 1) == {}
    store.db.execute("UPDATE inks SET data = '깨짐'")
    assert store.ink_pages() == {}


def test_a_broken_file_name_does_not_cut_the_answer(tmp_path):
    server, api = make_server(Store(tmp_path / "t.db"), token="test-token-not-a-secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    api.do_ping = lambda _: {"name": "보고\udc80.txt"}
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}/api/ping", data=b"{}", headers={"X-Token": api.token})
        with urllib.request.urlopen(request, timeout=5) as r:
            assert json.loads(r.read())["name"] == "보고\udc80.txt"
    finally:
        server.shutdown()
        server.server_close()
