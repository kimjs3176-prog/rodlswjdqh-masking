"""휴지통: 지운 것을 30일 동안 되살릴 수 있다."""
import json

import pytest

from worknote.store import Store

INK = json.dumps({"pages": [[{"c": "k", "w": 2, "p": [1, 1, 2, 2]}]]})


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "a.db")
    yield s
    s.close()


def test_meeting_comes_back_whole(store):
    m = store.add("meetings", title="주간 회의", date="2026-12-01 10:00")
    a = store.add("actions", meeting_id=m, task="자료 정리", due="2026-12-05", repeat="week")
    store.set_ink(m, INK)
    before, task = store.get("meetings", m), store.get("actions", a)
    store.delete("meetings", m)
    (item,) = store.trash()
    assert (item["table"], item["row"]["title"], item["actions"], item["ink"]) == ("meetings", "주간 회의", 1, True)
    table, new = store.untrash(item["uid"])
    after = store.get("meetings", new)
    assert table == "meetings" and [after[k] for k in ("uid", "title", "created")] == [before[k] for k in ("uid", "title", "created")]
    (back,) = store.actions(new)
    assert back["uid"] == task["uid"] and back["repeat"] == "week" and store.ink(new) == INK
    assert store.trash() == [] and store.export_data()["gone"] == []
    with pytest.raises(ValueError):
        store.untrash(item["uid"])


def test_task_whose_meeting_is_gone_becomes_own_task(store):
    m = store.add("meetings", title="회의")
    kept = store.add("meetings", title="다른 회의")
    a, b = store.add("actions", meeting_id=m, task="하나"), store.add("actions", meeting_id=kept, task="둘")
    ua, ub = store.get("actions", a)["uid"], store.get("actions", b)["uid"]
    store.delete("actions", a)
    store.delete("actions", b)
    store.delete("meetings", m)
    assert store.get("actions", store.untrash(ua)[1])["meeting_id"] == 0
    assert store.get("actions", store.untrash(ub)[1])["meeting_id"] == kept


def test_blank_unwanted_and_old_items_are_not_kept(store):
    store.delete("notes", store.add("notes", color="yellow"))
    store.delete("actions", store.add("actions", task="잘못 넣음"), keep=False)
    assert store.trash() == []
    store.delete("notes", store.add("notes", body="오래된 것"))
    store.delete("notes", store.add("notes", body="새것"))
    store.db.execute("UPDATE trash SET deleted = '2020-01-01 00:00:00' WHERE data LIKE '%오래된%'")
    assert [t["row"]["body"] for t in store.trash()] == ["새것"]
    store.empty_trash()
    assert store.trash() == [] and store.db.execute("SELECT count(*) FROM trash").fetchone()[0] == 0


def test_trash_stays_on_this_device_and_survives_merging(tmp_path, monkeypatch):
    clock = ["2026-12-01 09:00:00"]
    monkeypatch.setattr("worknote.store.now", lambda: clock[0])
    monkeypatch.setattr("worknote.store.Store._expire_trash", lambda self: None)
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    try:
        n = a.add("notes", body="함께 쓰던 메모")
        uid = a.get("notes", n)["uid"]
        b.merge_data(a.export_data())
        clock[0] = "2026-12-02 09:00:00"
        a.delete("notes", n)
        moved = a.export_data()
        assert "함께 쓰던 메모" not in json.dumps(moved, ensure_ascii=False)
        clock[0] = "2026-12-03 09:00:00"
        assert b.merge_data(moved)["deleted"] == 1 and [t["uid"] for t in b.trash()] == [uid]      # 받은 쪽에서도 되살릴 수 있다
        clock[0] = "2026-12-04 09:00:00"
        b.untrash(uid)
        assert b.merge_data(moved)["deleted"] == 0 and len(b.all("notes")) == 1                    # 다시 합쳐도 남는다
        a.merge_data(b.export_data())
        assert [r["uid"] for r in a.all("notes")] == [uid] and a.trash() == []
    finally:
        a.close()
        b.close()


def test_meeting_back_from_other_device_keeps_our_tasks(tmp_path, monkeypatch):
    clock = ["2026-12-01 09:00:00"]
    monkeypatch.setattr("worknote.store.now", lambda: clock[0])
    monkeypatch.setattr("worknote.store.Store._expire_trash", lambda self: None)
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    try:
        m = a.add("meetings", title="함께 보는 회의")
        uid = a.get("meetings", m)["uid"]
        b.merge_data(a.export_data())
        b.add("actions", meeting_id=b.all("meetings")[0]["id"], task="저쪽에서 더한 일")
        b.set_ink(b.all("meetings")[0]["id"], INK)
        clock[0] = "2026-12-02 09:00:00"
        a.delete("meetings", m)
        b.merge_data(a.export_data())
        assert b.all("meetings") == [] and b.trash()[0]["actions"] == 1
        clock[0] = "2026-12-03 09:00:00"
        a.untrash(uid)
        b.merge_data(a.export_data())
        (back,) = b.all("meetings")
        assert [t["task"] for t in b.actions(back["id"])] == ["저쪽에서 더한 일"] and b.ink(back["id"]) == INK and b.trash() == []
    finally:
        a.close()
        b.close()


def test_restore_survives_a_fast_clock_on_the_other_device(store, monkeypatch):
    n = store.add("notes", body="되살릴 것")
    uid = store.get("notes", n)["uid"]
    gone = {"app": "worknote", "tables": {}, "gone": [{"uid": uid, "table": "notes", "deleted": "2999-01-01 09:00:00"}]}
    assert store.merge_data(gone)["deleted"] == 1
    store.untrash(uid)
    assert store.merge_data(gone)["deleted"] == 0 and len(store.all("notes")) == 1


def test_newer_edits_in_our_trash_win_when_the_meeting_comes_back(tmp_path, monkeypatch):
    clock = ["2026-12-01 09:00:00"]
    monkeypatch.setattr("worknote.store.now", lambda: clock[0])
    monkeypatch.setattr("worknote.store.Store._expire_trash", lambda self: None)
    a, b = Store(tmp_path / "a.db"), Store(tmp_path / "b.db")
    try:
        m = a.add("meetings", title="함께 보는 회의")
        t = a.add("actions", meeting_id=m, task="처음 적은 일")
        a.set_ink(m, INK)
        b.merge_data(a.export_data())
        clock[0] = "2026-12-02 09:00:00"
        a.update("actions", t, task="고쳐 적은 일")
        newer = INK.replace("1", "2")
        a.set_ink(m, newer)
        clock[0] = "2026-12-03 09:00:00"
        a.delete("meetings", m)
        clock[0] = "2026-12-04 09:00:00"
        b.update("meetings", b.all("meetings")[0]["id"], title="저쪽에서 고친 회의")
        a.merge_data(b.export_data())
        (back,) = a.all("meetings")
        assert back["title"] == "저쪽에서 고친 회의" and [x["task"] for x in a.actions(back["id"])] == ["고쳐 적은 일"] and a.ink(back["id"]) == newer != INK and a.trash() == []
    finally:
        a.close()
        b.close()
