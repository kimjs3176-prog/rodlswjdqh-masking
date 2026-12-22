"""자동 백업을 다른 폴더에도 남기기."""
import sqlite3

import pytest

from worknote import mirror
from worknote.server import Api, ApiError
from worknote.store import Store


@pytest.fixture
def api(tmp_path):
    (tmp_path / "home").mkdir()
    a = Api(Store(tmp_path / "home" / "worknote.db"), token="t")
    yield a
    a.store.close()


def names(folder):
    return sorted(p.name for p in folder.iterdir())


def test_choose_copy_and_restore(api, tmp_path, monkeypatch):
    monkeypatch.setattr("worknote.mirror.platform.node", lambda: "내 PC/1")
    out = tmp_path / "usb"
    out.mkdir()
    api.store.add("notes", body="지킬 것")
    api.store.auto_backup()
    api.store.add("notes", body="오늘 더한 것")
    for day in range(10, 20):
        (out / f"worknote_내-PC-1_202601{day}.db").write_bytes(b"old")
    (out / "worknote_다른PC_20200101.db").write_bytes(b"other")
    (out / "보고서.docx").write_bytes(b"x")
    s = api.do_backup_to({"path": str(out)})["settings"]
    assert s["backup_to"] == str(out) and s["backup_to_at"] and not s["backup_to_error"]
    kept = names(out)
    assert "보고서.docx" in kept and "worknote_다른PC_20200101.db" in kept and len(kept) == 9
    new = kept[kept.index("worknote_내-PC-1_20260119.db") + 1]
    db = sqlite3.connect(out / new)
    assert db.execute("SELECT count(*) FROM notes").fetchone()[0] == 2            # 고르는 순간의 자료까지
    db.close()
    with api.store.db:
        api.store.db.execute("DELETE FROM notes")
    api.do_restore((out / new).read_bytes())
    assert len(api.store.all("notes")) == 2 and api.store.get_setting("backup_to") == str(out)


def test_once_a_day_and_retry_after_failure(api, tmp_path):
    out = tmp_path / "usb"
    out.mkdir()
    api.store.add("notes", body="하나")
    api.do_backup_to({"path": str(out)})
    (made,) = list(out.iterdir())
    made.unlink()
    api.mirror()
    assert names(out) == []                                 # 오늘은 이미 남겼다
    out.rmdir()
    last = api.store.get_setting("backup_to_at")
    api.mirror(force=True)
    assert "연결되어" in api.store.get_setting("backup_to_error") and api.store.get_setting("backup_to_at") == last
    out.mkdir()
    api.mirror()
    assert len(names(out)) == 1 and api.store.get_setting("backup_to_error") == ""
    assert api.do_backup_to({"path": ""})["settings"] == {"backup_to": "", "backup_to_at": "", "backup_to_error": ""} and len(names(out)) == 1


def test_not_into_the_data_folder_and_empty_data(api, tmp_path):
    with pytest.raises(ApiError):
        api.do_backup_to({"path": str(tmp_path / "home")})
    out = tmp_path / "usb"
    out.mkdir()
    assert api.do_backup_to({"path": str(out)})["settings"]["backup_to_error"] == "" and names(out) == []


def test_interrupted_copy_keeps_the_old_one(tmp_path, monkeypatch):
    src, out = tmp_path / "b", tmp_path / "o"
    src.mkdir()
    out.mkdir()
    (src / "worknote_20260101.db").write_bytes(b"new" * 10)
    first = mirror.copy_out(src, out)

    def broken(a, b):
        b.write_bytes(b"ne")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr("worknote.mirror.shutil.copyfile", broken)
    with pytest.raises(OSError) as e:
        mirror.copy_out(src, out)
    assert mirror.reason(e.value) == "빈 자리가 모자랍니다." and names(out) == [first.name] and first.read_bytes() == b"new" * 10
