# SPDX-License-Identifier: AGPL-3.0-or-later
"""자료 저장 (SQLite 파일 하나).

이 컴퓨터의 사용자 폴더에만 저장한다 (Windows: %APPDATA%\\WorkNote\\worknote.db).
"""

from __future__ import annotations

import csv
import io
import json
import os
import quopri
import re
import secrets
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA: dict[str, tuple[str, ...]] = {
    "notes": ("title", "body", "pinned", "color"),
    "contacts": ("name", "org", "dept", "position", "mobile", "phone", "email", "memo", "favorite"),
    "meetings": ("title", "date", "place", "attendees", "agenda", "content", "decisions"),
    "actions": ("meeting_id", "task", "owner", "due", "done", "repeat"),
    "stickies": ("body", "color"),       # 1.13 부터 메모로 합쳤다. 옛 자료를 옮겨 담을 때만 쓰고 늘 비어 있다
}
INT_COLUMNS = {"pinned", "favorite", "meeting_id", "done"}
ORDER = {
    "notes": "pinned DESC, updated DESC, id DESC",
    "contacts": "favorite DESC, name, id",
    "meetings": "date DESC, id DESC",
    "actions": "id",
    "stickies": "id",
}

# 연락처 CSV 의 열 이름. 가져올 때는 흔히 쓰는 다른 이름도 알아본다.
CONTACT_CSV = [
    ("name", "이름", ("성명", "성함", "name")),
    ("org", "소속", ("회사", "기관", "회사명", "기관명", "company")),
    ("dept", "부서", ("부서명", "팀", "department")),
    ("position", "직위", ("직급", "직책", "title")),
    ("mobile", "휴대전화", ("휴대폰", "핸드폰", "휴대전화번호", "mobile")),
    ("phone", "사무실 전화", ("전화", "전화번호", "사무실", "사무실전화", "내선", "phone")),
    ("email", "이메일", ("메일", "전자우편", "e-mail", "email")),
    ("memo", "메모", ("비고", "참고", "note")),
]

TRASH_DAYS = 30         # 지운 항목을 휴지통에 두는 날수
AUTO_BACKUPS = 7        # 날마다 남기는 자동 백업을 이만큼만 둔다
COPIES = 10                       # '합치기 전'·'복원 전' 사본은 저마다 이만큼까지
_CHOSUNG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def data_dir() -> Path:
    """자료 폴더. 시험할 때는 WORKNOTE_HOME 으로 바꿀 수 있다."""
    if os.environ.get("WORKNOTE_HOME"):
        return Path(os.environ["WORKNOTE_HOME"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "WorkNote"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "worknote"


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _after(stamp: str) -> str:
    """그때보다 1초 뒤."""
    try:
        return f"{datetime.strptime(stamp, '%Y-%m-%d %H:%M:%S') + timedelta(seconds=1):%Y-%m-%d %H:%M:%S}"
    except (ValueError, OverflowError):
        return ""


_JOINED = str.maketrans({"ㄳ": "ㄱㅅ", "ㄵ": "ㄴㅈ", "ㄶ": "ㄴㅎ", "ㄺ": "ㄹㄱ", "ㄻ": "ㄹㅁ", "ㄼ": "ㄹㅂ", "ㄽ": "ㄹㅅ", "ㄾ": "ㄹㅌ", "ㄿ": "ㄹㅍ", "ㅀ": "ㄹㅎ", "ㅄ": "ㅂㅅ"})


def split_joined(word: str) -> str:
    """첫소리를 이어 치면 자판이 겹받침으로 붙인다 (ㄱㅅ → ㄳ). 닿소리만 적은 말이면 다시 뗀다."""
    parts = word.translate(_JOINED)
    return parts if all(ch in _CHOSUNG for ch in parts) else word


def chosung(text: str) -> str:
    """한글 글자를 첫소리로 바꾼다 (홍길동 → ㅎㄱㄷ). 다른 글자는 그대로."""
    out = []
    for ch in text:
        code = ord(ch) - 0xAC00
        out.append(_CHOSUNG[code // 588] if 0 <= code < 11172 else ch)
    return "".join(out)


def format_phone(text: str) -> str:
    """숫자만 적은 전화번호에 줄표를 넣는다. 모르는 모양은 그대로 둔다."""
    raw = text.strip()
    if not re.fullmatch(r"[\d\s\-.()]+", raw):
        return raw
    d = re.sub(r"\D", "", raw)
    if d.startswith("050"):
        return raw
    groups = re.findall(r"\d+", raw)
    if len(groups) > 1 and len(groups[-1]) < 4:         # 뒤에 내선이 붙은 번호
        return raw
    if d.startswith("02") and len(d) in (9, 10):
        return f"02-{d[2:-4]}-{d[-4:]}"
    if d.startswith("0") and not d.startswith("02") and len(d) in (10, 11):
        return f"{d[:3]}-{d[3:-4]}-{d[-4:]}"
    if d.startswith("1") and len(d) == 8:
        return f"{d[:4]}-{d[4:]}"
    return raw


def new_uid(old: bool = False) -> str:
    """항목마다 붙이는, 어느 기기에서나 같은 번호. 번호가 없던 때(1.6 이하)의 항목은 'old-' 로 시작한다."""
    return ("old-" if old else "") + secrets.token_hex(12)


def _uid(value) -> str:
    """옮기기 파일에서 읽은 번호. 모양이 다르면 없는 것으로 본다."""
    return value if isinstance(value, str) and re.fullmatch(r"(?:ink:)?[0-9a-z-]{1,64}", value) else ""


def merge_key(table: str, row: dict) -> str:
    """두 기기의 자료에서 같은 항목을 알아보는 열쇠: 만든 때 + 이름(제목·이름·할 일·쪽지 첫 줄)."""
    name = {"notes": "title", "contacts": "name", "meetings": "title", "actions": "task", "stickies": "body"}[table]
    return f"{row.get('created', '')}|{str(row.get(name, '')).strip()[:40]}"


def matches(row: dict, query: str) -> bool:
    """찾을 말(띄어 쓴 낱말 모두)이 이 줄에 들어 있는지. 첫소리(ㅎㄱㄷ)와 줄표 없는 전화번호로도 찾는다."""
    words = query.casefold().split()
    if not words:
        return True
    text = " ".join(str(v) for k, v in row.items() if isinstance(v, str) and k not in ("created", "updated", "uid")).casefold()
    initials = digits = None
    for word in words:
        if word in text:
            continue
        word = split_joined(word)
        if all(ch in _CHOSUNG for ch in word):
            initials = initials if initials is not None else chosung(text)
            if word in initials:
                continue
        number = re.sub(r"[\s\-]", "", word)
        if number.isdigit() and len(number) >= 3:
            digits = digits if digits is not None else re.sub(r"[\s\-.()]", "", text)
            if number in digits:
                continue
        return False
    return True


class Store:
    def __init__(self, path: str | Path | None = None):
        if path is None:
            folder = data_dir()
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "worknote.db"
        self.path = Path(path) if str(path) != ":memory:" else None
        # 화면(웹 서버)의 여러 스레드가 함께 쓴다. 한 번에 하나씩만 쓰도록 부르는 쪽(server.Api)이 잠근다.
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        try:
            self._ensure_schema()
        except BaseException:
            self.db.close()                     # 열어 둔 채로 두면 Windows 에서 이 파일을 옮기거나 지울 수 없다
            raise

    def _ensure_schema(self) -> None:
        """표가 없으면 만들고, 옛 버전의 자료(백업 포함)에 없는 열은 더한다."""
        def column(c: str) -> str:
            return f"{c} INTEGER NOT NULL DEFAULT 0" if c in INT_COLUMNS else f"{c} TEXT NOT NULL DEFAULT ''"

        with self.db:
            for table, cols in SCHEMA.items():
                defs = ", ".join(column(c) for c in (*cols, "created", "updated", "uid"))
                self.db.execute(f"CREATE TABLE IF NOT EXISTS {table} (id INTEGER PRIMARY KEY AUTOINCREMENT, {defs})")
                have = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
                for c in (*cols, "created", "updated", "uid"):
                    if c not in have:
                        self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column(c)}")
                for r in self.db.execute(f"SELECT id FROM {table} WHERE uid = ''").fetchall():
                    self.db.execute(f"UPDATE {table} SET uid = ? WHERE id = ?", [new_uid(old=True), r["id"]])
            self.db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # 회의록 손글씨 (쪽마다 획 목록, JSON). 크기가 커서 처음 불러올 때 보내지 않고 회의록을 열 때 따로 읽는다.
            self.db.execute("CREATE TABLE IF NOT EXISTS inks (meeting_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated TEXT NOT NULL DEFAULT '')")
            # 지운 항목의 번호와 때 (내용은 남기지 않는다). 다른 기기와 합칠 때 그쪽에서도 지우고, 지운 것이 되살아나지 않게 한다.
            self.db.execute("CREATE TABLE IF NOT EXISTS gone (uid TEXT PRIMARY KEY, tbl TEXT NOT NULL, deleted TEXT NOT NULL)")
            # 휴지통: 지운 항목의 내용. 이 기기에만 두고 옮기기 파일에는 넣지 않는다.
            self.db.execute("CREATE TABLE IF NOT EXISTS trash (uid TEXT PRIMARY KEY, tbl TEXT NOT NULL, deleted TEXT NOT NULL, data TEXT NOT NULL)")
            self._expire_trash()
        self._absorb_stickies()

    def _absorb_stickies(self) -> None:
        """따로 있던 쪽지(1.12 이하)를 메모로 옮긴다. 글·색·만든 때·번호는 그대로다."""
        if self.db.execute("SELECT 1 FROM stickies LIMIT 1").fetchone() is None:
            return
        self.keep_copy("쪽지 합치기 전")
        with self.db:
            self.db.execute("INSERT INTO notes (body, color, created, updated, uid) SELECT body, color, created, updated, uid FROM stickies "
                            "WHERE trim(body) <> '' AND uid NOT IN (SELECT uid FROM notes) ORDER BY id")
            self.db.execute("DELETE FROM stickies")
            self.db.execute("UPDATE gone SET tbl = 'notes' WHERE tbl = 'stickies'")

    def close(self) -> None:
        self.db.close()

    # ------------------------------------------------------------ 기본 동작

    @staticmethod
    def _check(table: str, values: dict) -> None:
        unknown = set(values) - set(SCHEMA[table])
        if unknown:
            raise KeyError(f"{table}: {sorted(unknown)}")

    def add(self, table: str, **values) -> int:
        self._check(table, values)
        stamp = now()
        cols = [*values, "created", "updated", "uid"]
        with self.db:
            cur = self.db.execute(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                [*values.values(), stamp, stamp, new_uid()],
            )
        return cur.lastrowid

    def update(self, table: str, row_id: int, **values) -> None:
        self._check(table, values)
        sets = ", ".join(f"{c} = ?" for c in [*values, "updated"])
        with self.db:
            self.db.execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*values.values(), now(), row_id])

    def delete(self, table: str, row_id: int, keep: bool = True) -> None:
        """지운다. keep 이면 내용을 휴지통에 남긴다 (방금 넣은 것을 되돌리는 때처럼 남길 까닭이 없으면 False)."""
        self._check(table, {})
        with self.db:
            row = self.get(table, row_id)
            if row is not None:
                if keep:
                    self._to_trash(table, row)
                self._bury(row["uid"], table, now())
            self._drop(table, row_id)

    def _bury(self, uid: str, table: str, when: str) -> None:
        """지운 것으로 적어 둔다. 이미 적혀 있으면 더 늦은 때를 남긴다."""
        self.db.execute("INSERT INTO gone (uid, tbl, deleted) VALUES (?, ?, ?) "
                        "ON CONFLICT(uid) DO UPDATE SET deleted = max(deleted, excluded.deleted)", [uid, table, when])

    # ------------------------------------------------------------ 휴지통

    def _expire_trash(self) -> None:
        self.db.execute("DELETE FROM trash WHERE deleted < ?", [f"{datetime.now() - timedelta(days=TRASH_DAYS):%Y-%m-%d %H:%M:%S}"])

    def _to_trash(self, table: str, row: dict) -> None:
        """지우기 직전의 내용을 휴지통에 담는다. 회의록은 딸린 할 일과 손글씨까지. 아무것도 적지 않은 것은 담지 않는다."""
        kept = {"row": row}
        if table == "meetings":
            ink = self.db.execute("SELECT data, updated FROM inks WHERE meeting_id = ?", [row["id"]]).fetchone()
            kept.update(actions=self.actions(row["id"]), ink=dict(ink) if ink else None)
        elif table == "actions" and row["meeting_id"]:
            home = self.get("meetings", row["meeting_id"])
            kept["meeting"] = home["uid"] if home else ""
        if kept.get("actions") or kept.get("ink") or any(str(row[c]).strip() for c in SCHEMA[table] if c not in INT_COLUMNS | {"color", "repeat"}):
            self.db.execute("INSERT OR REPLACE INTO trash (uid, tbl, deleted, data) VALUES (?, ?, ?, ?)",
                            [row["uid"], table, now(), json.dumps(kept, ensure_ascii=False)])

    def trash(self) -> list[dict]:
        """휴지통의 항목들 (늦게 지운 것부터)."""
        with self.db:
            self._expire_trash()
        found = []
        for r in self.db.execute("SELECT * FROM trash ORDER BY deleted DESC, rowid DESC"):
            if self.db.execute(f"SELECT 1 FROM {r['tbl']} WHERE uid = ?", [r["uid"]]).fetchone():
                continue                                # 다른 기기와 합치면서 이미 돌아온 항목
            data = json.loads(r["data"])
            found.append({"uid": r["uid"], "table": r["tbl"], "deleted": r["deleted"], "row": data["row"],
                          "actions": len(data.get("actions") or []), "ink": bool(data.get("ink"))})
        return found

    def untrash(self, uid: str) -> tuple[str, int]:
        """휴지통에서 되살린다. (표, 번호)를 돌려준다. 지금 고친 것으로 쳐서, 다른 기기와 합쳐도 다시 지워지지 않게 한다."""
        r = self.db.execute("SELECT * FROM trash WHERE uid = ?", [uid]).fetchone()
        if r is None:
            raise ValueError("지운 항목 목록에 없는 것입니다. 이미 되살렸거나 보관 기간이 지났습니다.")
        table, data = r["tbl"], json.loads(r["data"])
        # 지운 기기의 시계가 빨라도 다시 지워지지 않게, 지운 때보다는 늦게 고친 것으로 한다
        buried = self.db.execute("SELECT deleted FROM gone WHERE uid = ?", [uid]).fetchone()
        stamp = max(now(), _after(buried["deleted"]) if buried else "")

        def put(table, row, **changed):
            here = self.db.execute(f"SELECT id FROM {table} WHERE uid = ?", [row["uid"]]).fetchone()
            if here is not None:                        # 이미 돌아와 있으면 그대로 둔다
                return here["id"]
            row = {k: v for k, v in {**row, **changed, "updated": stamp}.items() if k in (*SCHEMA[table], "created", "updated", "uid")}
            self.db.execute("DELETE FROM gone WHERE uid = ?", [row["uid"]])
            return self.db.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", [*row.values()]).lastrowid

        with self.db:
            changed = {}
            if table == "actions" and data["row"]["meeting_id"]:       # 회의록이 이미 없으면 따로 적은 할 일로 되살린다
                home = self.db.execute("SELECT id FROM meetings WHERE uid = ?", [data.get("meeting", "")]).fetchone()
                changed["meeting_id"] = home["id"] if home else 0
            new_id = put(table, data["row"], **changed)
            for a in data.get("actions") or []:
                put("actions", a, meeting_id=new_id)
            if data.get("ink"):
                self.db.execute("INSERT OR IGNORE INTO inks (meeting_id, data, updated) VALUES (?, ?, ?)",
                                [new_id, data["ink"]["data"], data["ink"]["updated"]])
            self.db.execute("DELETE FROM trash WHERE uid = ?", [uid])
        return table, new_id

    def _settle_trash(self) -> None:
        """합치면서 저쪽에서 돌아온 항목은 휴지통에서 뺀다. 회의록이면 저쪽에 없던 할 일과 손글씨를 이쪽 휴지통에서 채운다."""
        for r in self.db.execute("SELECT * FROM trash").fetchall():
            here = self.db.execute(f"SELECT id FROM {r['tbl']} WHERE uid = ?", [r["uid"]]).fetchone()
            if here is None:
                continue
            data = json.loads(r["data"])
            for a in data.get("actions") or []:
                old = self.db.execute("SELECT id FROM actions WHERE uid = ? AND updated < ?", [a["uid"], a["updated"]]).fetchone()
                if old:                        # 저쪽 것보다 나중에 고친 할 일: 이쪽 내용을 살린다
                    cols = [c for c in (*SCHEMA["actions"], "updated") if c in a and c != "meeting_id"]
                    self.db.execute(f"UPDATE actions SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?", [*(a[c] for c in cols), old["id"]])
                elif not any(self.db.execute(q, [a["uid"]]).fetchone() for q in ("SELECT 1 FROM actions WHERE uid = ?", "SELECT 1 FROM gone WHERE uid = ?")):
                    a = {k: v for k, v in {**a, "meeting_id": here["id"]}.items() if k in (*SCHEMA["actions"], "created", "updated", "uid")}
                    self.db.execute(f"INSERT INTO actions ({', '.join(a)}) VALUES ({', '.join('?' * len(a))})", [*a.values()])
            if data.get("ink") and not self.db.execute("SELECT 1 FROM gone WHERE uid = ?", ["ink:" + r["uid"]]).fetchone():
                self.db.execute("INSERT INTO inks (meeting_id, data, updated) VALUES (?, ?, ?) ON CONFLICT (meeting_id) DO UPDATE SET data = excluded.data, updated = excluded.updated "
                                "WHERE excluded.updated > inks.updated", [here["id"], data["ink"]["data"], data["ink"]["updated"]])
            self.db.execute("DELETE FROM trash WHERE uid = ?", [r["uid"]])

    def empty_trash(self, uid: str = "") -> None:
        """휴지통에서 하나를(uid 가 없으면 모두) 완전히 지운다."""
        with self.db:
            self.db.execute("DELETE FROM trash WHERE uid = ? OR ? = ''", [uid, uid])

    def _drop(self, table: str, row_id: int) -> None:
        if table == "meetings":                 # 딸린 할 일과 손글씨는 회의록을 지운 것에 포함된다 (따로 적지 않는다)
            self.db.execute("DELETE FROM actions WHERE meeting_id = ?", [row_id])
            self.db.execute("DELETE FROM inks WHERE meeting_id = ?", [row_id])
        self.db.execute(f"DELETE FROM {table} WHERE id = ?", [row_id])

    def get(self, table: str, row_id: int) -> dict | None:
        self._check(table, {})
        row = self.db.execute(f"SELECT * FROM {table} WHERE id = ?", [row_id]).fetchone()
        return dict(row) if row else None

    def all(self, table: str, query: str = "") -> list[dict]:
        self._check(table, {})
        rows = [dict(r) for r in self.db.execute(f"SELECT * FROM {table} ORDER BY {ORDER[table]}")]
        return [r for r in rows if matches(r, query)] if query.strip() else rows

    def purge_empty(self) -> None:
        """'새로 만들기'만 누르고 아무것도 적지 않은 빈 항목을 지운다."""
        with self.db:
            for table, blank in (
                ("notes", "trim(title) = '' AND trim(body) = ''"),
                ("contacts", "trim(name || org || dept || position || mobile || phone || email || memo) = ''"),
                ("meetings", "trim(title || place || attendees || agenda || content || decisions) = '' "
                             "AND id NOT IN (SELECT meeting_id FROM actions) AND id NOT IN (SELECT meeting_id FROM inks)"),
                ("actions", "meeting_id = 0 AND trim(task) = ''"),
            ):
                for r in self.db.execute(f"SELECT id, uid, updated FROM {table} WHERE {blank}").fetchall():
                    self._bury(r["uid"], table, r["updated"])       # 내용을 비운 때 지운 것으로 본다
                    self._drop(table, r["id"])

    # ------------------------------------------------------------ 설정

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM settings WHERE key = ?", [key]).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", [key, value])

    # ------------------------------------------------------------ 회의록

    def actions(self, meeting_id: int) -> list[dict]:
        rows = self.db.execute("SELECT * FROM actions WHERE meeting_id = ? ORDER BY id", [meeting_id])
        return [dict(r) for r in rows]

    def open_action_count(self, meeting_id: int) -> int:
        return self.db.execute(
            "SELECT count(*) FROM actions WHERE meeting_id = ? AND done = 0", [meeting_id]
        ).fetchone()[0]

    def ink(self, meeting_id: int) -> str:
        row = self.db.execute("SELECT data FROM inks WHERE meeting_id = ?", [meeting_id]).fetchone()
        return row["data"] if row else ""

    def set_ink(self, meeting_id: int, data: str) -> None:
        """손글씨를 저장한다. 빈 값이면 지운다."""
        with self.db:
            if data:
                self.db.execute("INSERT OR REPLACE INTO inks (meeting_id, data, updated) VALUES (?, ?, ?)", [meeting_id, data, now()])
                self.db.execute("UPDATE meetings SET updated = ? WHERE id = ?", [now(), meeting_id])
                self.db.execute("DELETE FROM gone WHERE uid = (SELECT 'ink:' || uid FROM meetings WHERE id = ?)", [meeting_id])
            elif self.ink(meeting_id):
                self.db.execute("DELETE FROM inks WHERE meeting_id = ?", [meeting_id])
                if m := self.get("meetings", meeting_id):
                    self._bury(f"ink:{m['uid']}", "inks", now())

    def ink_pages(self, meeting_id: int | None = None) -> dict[int, int]:
        """손글씨가 있는 회의록과 그 쪽 수. 손글씨를 다 풀지 않고 데이터베이스가 센다 (쌓이면 수십 MB 가 된다)."""
        rows = self.db.execute("SELECT meeting_id, CASE WHEN json_valid(data) THEN json_array_length(data, '$.pages') END AS pages FROM inks"
                               + (" WHERE meeting_id = ?" if meeting_id is not None else ""), [] if meeting_id is None else [meeting_id])
        return {r["meeting_id"]: r["pages"] for r in rows if r["pages"] is not None}

    def next_meeting(self, meeting_id: int, when: str) -> int:
        """이 회의를 이어 다음 회의를 만든다: 이름·장소·참석자를 옮기고, 끝내지 못한 할 일은 새 회의로 넘긴다."""
        m = self.get("meetings", meeting_id)
        if m is None:
            raise KeyError(meeting_id)
        with self.db:
            new = self.add("meetings", title=m["title"], date=when, place=m["place"], attendees=m["attendees"])
            self.db.execute("UPDATE actions SET meeting_id = ?, updated = ? WHERE meeting_id = ? AND done = 0",
                            [new, now(), meeting_id])
        return new

    def meeting_text(self, meeting_id: int) -> str:
        """회의록을 메일·메신저에 붙여 넣기 좋은 글로 만든다."""
        m = self.get("meetings", meeting_id)
        if m is None:
            return ""
        lines = [f"[회의록] {m['title'] or '(제목 없음)'}", ""]
        for label, key in (("일시", "date"), ("장소", "place"), ("참석자", "attendees")):
            if (m[key] or "").strip():
                lines.append(f"■ {label}: {m[key].strip()}")
        for label, key in (("안건", "agenda"), ("회의 내용", "content"), ("결정 사항", "decisions")):
            if (m[key] or "").strip():
                lines += ["", f"■ {label}", m[key].strip()]
        pages = self.ink_pages(meeting_id).get(meeting_id, 0)
        if pages:
            lines += ["", f"■ 손글씨 메모 {pages}쪽 (서무비서에 그림으로 있음)"]
        todo = self.actions(meeting_id)
        if todo:
            lines += ["", "■ 할 일"]
            for a in todo:
                extra = ", ".join(x for x in (a["owner"], f"{a['due']}까지" if a["due"] else "") if x)
                lines.append(f"  {'[완료]' if a['done'] else '[ ]'} {a['task']}" + (f" ({extra})" if extra else ""))
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------ 연락처 CSV

    def contacts_csv(self) -> bytes:
        """연락처 전체를 CSV 로. utf-8-sig 라서 엑셀에서 바로 열어도 한글이 깨지지 않는다."""
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow([label for _, label, _ in CONTACT_CSV])
        for r in self.all("contacts"):
            writer.writerow([r[key] for key, _, _ in CONTACT_CSV])
        return out.getvalue().encode("utf-8-sig")

    def export_contacts(self, path: str | Path) -> int:
        Path(path).write_bytes(self.contacts_csv())
        return len(self.all("contacts"))

    def contacts_vcf(self) -> bytes:
        """연락처 전체를 vCard(.vcf) 로. 휴대전화·아웃룩·구글 주소록으로 옮길 때 쓴다."""
        def esc(text: str) -> str:
            return text.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")

        cards = []
        for c in self.all("contacts"):
            lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{esc(c['name'])}", f"N:{esc(c['name'])};;;;"]
            if c["org"] or c["dept"]:
                lines.append(f"ORG:{esc(c['org'])};{esc(c['dept'])}" if c["dept"] else f"ORG:{esc(c['org'])}")
            if c["position"]:
                lines.append(f"TITLE:{esc(c['position'])}")
            if c["mobile"]:
                lines.append(f"TEL;TYPE=CELL:{c['mobile']}")
            if c["phone"]:
                lines.append(f"TEL;TYPE=WORK:{c['phone']}")
            if c["email"]:
                lines.append(f"EMAIL;TYPE=INTERNET:{c['email']}")
            if c["memo"]:
                lines.append(f"NOTE:{esc(c['memo'])}")
            cards.append("\r\n".join([*lines, "END:VCARD"]))
        return ("\r\n".join(cards) + "\r\n").encode("utf-8")

    @staticmethod
    def _vcard_rows(text: str) -> list[list[str]]:
        """vCard 글을 CSV 와 같은 모양(첫 줄은 열 이름)으로 바꾼다."""
        lines: list[str] = []
        for line in text.splitlines():                          # 긴 줄을 나눠 적은 것을 다시 잇는다
            quoted = bool(lines) and "QUOTED-PRINTABLE" in lines[-1].split(":", 1)[0].upper()
            if quoted and lines[-1].endswith("="):
                lines[-1] = lines[-1][:-1] + line
            elif lines and line[:1] in (" ", "\t"):
                lines[-1] += line[1:]
            else:
                lines.append(line)

        def plain(head: str, value: str) -> str:
            """안드로이드·옛 아웃룩의 =ED=99=8D 꼴(vCard 2.1)을 글자로."""
            if "QUOTED-PRINTABLE" not in head.upper():
                return value
            raw = quopri.decodestring(value.encode("utf-8"))
            for encoding in ("utf-8", "cp949"):
                try:
                    return raw.decode(encoding).replace("\r\n", "\n").replace("\n", "\\n")
                except UnicodeError:
                    continue
            return value

        def unesc(value: str) -> str:
            return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)

        rows = [["이름", "소속", "부서", "직위", "휴대전화", "사무실 전화", "이메일", "메모"]]
        card: dict[str, str] | None = None
        tels: list[tuple[str, str]] = []
        mails: list[str] = []
        for line in lines:
            if ":" not in line:
                continue
            head, value = line.split(":", 1)
            value = plain(head, value)
            name, *params = head.split(";")
            name = name.split(".")[-1].upper()               # item1.TEL 같은 묶음 이름
            kinds = ",".join(params).upper()
            if name == "BEGIN":
                card, tels, mails = {}, [], []
            elif name == "END" and card is not None:
                Store._place_numbers(card, tels, mails)
                if not card.get("fn"):
                    card["fn"] = card.get("n", "")
                rows.append([card.get(k, "") for k in ("fn", "org", "dept", "title", "cell", "work", "email", "note")])
                card = None
            elif card is None:
                continue
            elif name == "FN":
                card["fn"] = unesc(value).strip()
            elif name == "N":
                parts = [unesc(p).strip() for p in re.split(r"(?<!\\);", value)]
                card["n"] = "".join(parts[:2]) if all(re.fullmatch(r"[가-힣]*", p) for p in parts[:2]) else " ".join(reversed([p for p in parts[:2] if p]))
            elif name == "ORG":
                org, dept, *_ = re.split(r"(?<!\\);", value) + [""]
                card["org"], card["dept"] = unesc(org).strip(), unesc(dept).strip()
            elif name == "TITLE":
                card["title"] = unesc(value).strip()
            elif name == "TEL":
                number = value.strip()
                if re.match(r"\+82[\s\-]?", number):                 # 휴대전화에서 내보낸 +82 10-… → 010-…
                    number = "0" + re.sub(r"^\+82[\s\-]?0?", "", number)
                if number:
                    kind = ("fax" if "FAX" in kinds else "cell" if "CELL" in kinds or ("WORK" not in kinds and re.sub(r"\D", "", number).startswith("010"))
                            else "work" if "WORK" in kinds else "home" if "HOME" in kinds else "tel")
                    tels.append((kind, number))
            elif name == "EMAIL":
                if value.strip():
                    mails.append(value.strip())
            elif name == "NOTE":
                card["note"] = unesc(value).strip()
        return rows

    @staticmethod
    def _place_numbers(card: dict[str, str], tels: list[tuple[str, str]], mails: list[str]) -> None:
        """번호를 종류대로 휴대전화와 사무실 전화에 넣는다. 자리가 없는 번호와 메일은 버리지 않고 메모에 적는다."""
        left = list(tels)
        for slot, kinds in (("cell", ("cell",)), ("work", ("work",)), ("work", ("tel", "home", "cell")), ("cell", ("tel", "work", "home"))):
            pick = next((t for kind in kinds for t in left if t[0] == kind), None)
            if slot not in card and pick:
                card[slot] = pick[1]
                left.remove(pick)
        if mails:
            card["email"] = mails[0]
        names = {"fax": "팩스", "home": "집", "cell": "휴대전화"}
        extra = [f"{names.get(kind, '전화')}: {number}" for kind, number in left] + [f"메일: {m}" for m in mails[1:]]
        if extra:
            card["note"] = "\n".join(filter(None, [card.get("note", ""), *extra]))

    def import_contacts(self, source: str | Path | bytes) -> tuple[int, int]:
        """CSV 나 vCard(.vcf) 파일(경로나 내용)에서 연락처를 가져온다. (새로 넣은 수, 이미 있어 건너뛴 수)를 돌려준다."""
        data = source if isinstance(source, bytes) else Path(source).read_bytes()
        for encoding in ("utf-8-sig", "cp949", "utf-16"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeError:
                continue
        else:
            raise ValueError("파일의 글자를 읽을 수 없습니다. CSV(UTF-8) 형식으로 저장해 주세요.")
        if text.lstrip().upper().startswith("BEGIN:VCARD"):
            rows = self._vcard_rows(text)
        else:
            first = text.split("\n", 1)[0]
            delimiter = max(",\t;", key=first.count)        # 엑셀의 '유니코드 텍스트'(탭), 세미콜론 CSV 도 받는다
            rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if r]
        if not rows:
            return 0, 0
        names = {}
        for key, label, others in CONTACT_CSV:
            for alias in (label, *others):
                names[alias.replace(" ", "").casefold()] = key
        header = [names.get(h.replace(" ", "").casefold()) for h in rows[0]]
        if "name" not in header:
            raise ValueError("첫 줄에 '이름' 열이 있어야 합니다. (이름, 소속, 부서, 직위, 휴대전화, 사무실 전화, 이메일, 메모)")
        titles = [h.replace(" ", "") for h in rows[0]]
        family = titles.index("성") if "성" in titles and "이름" in titles else None      # 성과 이름이 다른 열인 주소록

        def ident(r) -> tuple:                      # 휴대전화도 메일도 없으면 이름만으로 같은 사람이라고 보지 않는다
            who = (r.get("name", ""), r.get("mobile", ""), r.get("email", ""))
            return who if who[1] or who[2] else (*who, r.get("phone", ""), r.get("org", ""), r.get("dept", ""))

        seen = {ident(r) for r in self.all("contacts")}
        added = skipped = 0
        stamp = now()
        with self.db:                               # 한 번에 넣는다: 빠르고, 중간에 멈춰도 반만 들어가지 않는다
            for row in rows[1:]:
                values: dict[str, str] = {}
                for key, cell in zip(header, row):
                    if key and not values.get(key):     # 같은 뜻의 열이 둘이면(전화, 사무실 전화) 먼저 채워진 값을 쓴다
                        values[key] = cell.strip()
                if family is not None and family < len(row) and values.get("name") and not values["name"].startswith(row[family].strip() or "\0"):
                    values["name"] = row[family].strip() + values["name"]
                if not any(values.get(k) for k in ("name", "mobile", "phone", "email")):      # 이름이 없어도 번호나 메일이 있으면 버리지 않는다
                    continue
                for key in ("mobile", "phone"):
                    if values.get(key):
                        values[key] = format_phone(values[key])
                who = ident(values)
                if who in seen:
                    skipped += 1
                    continue
                seen.add(who)
                cols = [*values, "created", "updated", "uid"]
                self.db.execute(f"INSERT INTO contacts ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                                [*values.values(), stamp, stamp, new_uid()])
                added += 1
        return added, skipped

    # ------------------------------------------------------------ 휴대폰판과 주고받기 (JSON)

    def export_data(self) -> dict:
        """휴대폰판·다른 PC 로 옮길 자료 전체. 설정과 API 키는 넣지 않는다."""
        rows = self.db.execute("SELECT meeting_id, data, updated FROM inks").fetchall()
        return {"app": "worknote", "v": 1, "exported": now(), "tables": {t: self.all(t) for t in SCHEMA},
                "inks": {str(r["meeting_id"]): r["data"] for r in rows},
                "ink_stamps": {str(r["meeting_id"]): r["updated"] for r in rows},
                "gone": [{"uid": r["uid"], "table": r["tbl"], "deleted": r["deleted"]} for r in self.db.execute("SELECT * FROM gone")]}

    def merge_data(self, data: dict) -> dict[str, int]:
        """옮겨 온 자료를 지금 자료에 합친다. 같은 항목(번호 uid 가 같은 것)은 더 늦게 고친 쪽을 남기고, 없는 항목은 더하고,
        저쪽에서 지운 항목은 지운다. 지운 뒤에 다른 기기에서 고친 항목은 남긴다. 더한·바꾼·지운 수를 돌려준다."""
        if isinstance(data, dict) and data.get("app") == "worknote" and data.get("enc"):
            raise ValueError("암호가 걸린 옮기기 파일입니다. 암호를 넣어 주세요.")
        if not isinstance(data, dict) or data.get("app") != "worknote" or not isinstance(data.get("tables"), dict):
            raise ValueError("서무비서에서 내보낸 옮기기 파일(.json)이 아닙니다.")
        self.keep_copy("합치기 전")
        added = updated = deleted = 0
        ids: dict[str, dict[int, int]] = {t: {} for t in SCHEMA}
        stamp_of: dict[int, str] = {}                   # 받은 회의록마다 고친 때 (손글씨의 때가 따로 없는 옛 파일에 쓴다)

        def rows(table):
            got = data["tables"].get(table) or []
            got = [r for r in got if isinstance(r, dict)] if isinstance(got, list) else []
            return got + [{**r, "sticky": True} for r in rows("stickies")] if table == "notes" else got      # 옛 버전의 쪽지는 메모로 받는다

        def clean(table, r):
            out = {}
            for c in SCHEMA[table]:
                v = r.get(c, 0 if c in INT_COLUMNS else "")
                out[c] = (int(v) if str(v).lstrip("-").isdigit() else 0) if c in INT_COLUMNS else ("" if v is None else str(v))
            return out

        def legacy(uid):                                # 번호가 없던 때의 항목: 두 기기에 서로 다른 번호로 있을 수 있다
            return not uid or uid.startswith("old-")

        # 회의록은 딸린 할 일을 고친 것도 고친 것으로 친다
        latest: dict[str, str] = {}
        for a in rows("actions"):
            key = str(a.get("meeting_id"))
            latest[key] = max(latest.get(key, ""), str(a.get("updated") or ""))

        with self.db:
            # 1) 저쪽에서 지운 것
            for g in data["gone"] if isinstance(data.get("gone"), list) else []:
                uid, table, when = (_uid(g.get("uid")), g.get("table"), str(g.get("deleted") or "")) if isinstance(g, dict) else ("", "", "")
                if not uid or not when:
                    continue
                table = "notes" if table == "stickies" else table
                if table == "inks":
                    here = self.db.execute("SELECT i.meeting_id, i.updated FROM inks i JOIN meetings m ON m.id = i.meeting_id WHERE m.uid = ?",
                                           [uid.removeprefix("ink:")]).fetchone()
                    if here is not None:
                        if here["updated"] > when:
                            continue
                        self.db.execute("DELETE FROM inks WHERE meeting_id = ?", [here["meeting_id"]])
                        updated += 1
                elif table in SCHEMA:
                    here = self.db.execute(f"SELECT id, updated FROM {table} WHERE uid = ?", [uid]).fetchone()
                    if here is not None:
                        last = here["updated"]
                        if table == "meetings":
                            last = max([last, *(a["updated"] for a in self.actions(here["id"]))])
                        if last > when:
                            continue                    # 지운 뒤에 이쪽에서 고쳤다: 남긴다
                        self._to_trash(table, self.get(table, here["id"]))
                        self._drop(table, here["id"])
                        deleted += 1
                else:
                    continue
                self._bury(uid, table, when)
            gone = {r["uid"]: r["deleted"] for r in self.db.execute("SELECT uid, deleted FROM gone")}

            # 2) 저쪽에 있는 것
            for table in ("notes", "contacts", "meetings", "actions"):
                mine: dict[str, list[dict]] = {}
                by_uid: dict[str, dict] = {}
                for r in self.all(table):
                    mine.setdefault(r["created"], []).append(r)
                    by_uid[r["uid"]] = r
                incoming = rows(table)
                theirs = {_uid(r.get("uid")) for r in incoming}
                stamps: dict[str, int] = {}
                for r in incoming:
                    stamps[str(r.get("created") or "")] = stamps.get(str(r.get("created") or ""), 0) + 1
                used: set[int] = set()                  # 이미 짝을 지은 항목 (하나에 둘을 겹쳐 쓰지 않게)
                for r in incoming:
                    values = clean(table, r)
                    if table == "actions" and values["meeting_id"]:
                        values["meeting_id"] = ids["meetings"].get(values["meeting_id"], -1)
                        if values["meeting_id"] < 0:
                            continue                    # 회의록을 못 찾은(또는 지운) 할 일
                    stamp_c, stamp_u = str(r.get("created") or now()), str(r.get("updated") or now())
                    uid = _uid(r.get("uid"))
                    their = int(r["id"]) if str(r.get("id", "")).isdigit() else None
                    old = by_uid.get(uid) if uid else None
                    if old is not None and old["id"] in used:
                        old, uid = None, ""             # 한 파일에 같은 번호가 둘: 뒤의 것은 다른 항목으로 본다
                    if old is None and uid in gone:
                        last = max(stamp_u, latest.get(str(r.get("id")), "")) if table == "meetings" else stamp_u
                        if last <= gone[uid]:
                            continue                    # 이쪽에서 지운 항목
                        self.db.execute("DELETE FROM gone WHERE uid = ?", [uid])      # 지운 뒤에 저쪽에서 고쳤다: 되살린다
                    elif old is None:
                        # 번호로 못 찾으면 옛 항목끼리만: 만든 때가 같고 이름도 같으면 같은 것. 이름이 다르면(고친 경우) 그때 만든 것이
                        # 양쪽에 하나씩뿐일 때만 같은 것으로 본다. 헷갈리면 덮어쓰지 않고 새로 더한다.
                        same = [o for o in mine.get(stamp_c, []) if o["id"] not in used and o["uid"] not in theirs
                                and (legacy(uid) or legacy(o["uid"]))]
                        named = [o for o in same if merge_key(table, o) == merge_key(table, {**values, "created": stamp_c})]
                        alone = len(same) == 1 and len(mine.get(stamp_c, [])) == 1 and stamps.get(stamp_c, 0) == 1
                        old = named[0] if named else (same[0] if alone else None)
                        if old is not None and uid and uid < old["uid"]:      # 양쪽이 같은 번호를 쓰게 맞춘다 (숫자·a~f 로 시작하는 새 번호가 먼저)
                            self.db.execute(f"UPDATE {table} SET uid = ? WHERE id = ?", [uid, old["id"]])
                    if old is not None:
                        used.add(old["id"])
                        if r.get("sticky"):             # 쪽지에는 없던 칸은 이쪽 것을 둔다
                            values.update(title=old["title"], pinned=old["pinned"])
                        if table == "actions" and "repeat" not in r:      # 반복을 모르던 버전의 파일
                            values["repeat"] = old["repeat"]
                        if stamp_u > old["updated"]:
                            sets = ", ".join(f"{c} = ?" for c in [*values, "updated"])
                            self.db.execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*values.values(), stamp_u, old["id"]])
                            updated += any(values[c] != old[c] for c in values)
                        here_id = old["id"]
                    else:
                        cols = [*values, "created", "updated", "uid"]
                        row = {**values, "created": stamp_c, "updated": stamp_u, "uid": uid or new_uid(old=True)}
                        here_id = self.db.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                                                  [row[c] for c in cols]).lastrowid
                        mine.setdefault(stamp_c, []).append({**row, "id": here_id})
                        by_uid[row["uid"]] = {**row, "id": here_id}
                        used.add(here_id)
                        added += 1
                    if their is not None:
                        ids[table][their] = here_id
                        if table == "meetings":
                            stamp_of[their] = stamp_u

            # 3) 손글씨: 더 늦게 쓴 쪽을 남긴다
            inks = data.get("inks") if isinstance(data.get("inks"), dict) else {}
            ink_stamps = data.get("ink_stamps") if isinstance(data.get("ink_stamps"), dict) else {}
            for their_id, ink in inks.items():
                mid = ids["meetings"].get(int(their_id)) if str(their_id).isdigit() else None
                if not mid or not isinstance(ink, str) or not ink:
                    continue
                when = str(ink_stamps.get(their_id) or stamp_of.get(int(their_id), ""))
                here = self.db.execute("SELECT data, updated FROM inks WHERE meeting_id = ?", [mid]).fetchone()
                key = "ink:" + self.get("meetings", mid)["uid"]
                if here is None and key in gone and when <= gone[key]:
                    continue                            # 이쪽에서 지운 손글씨
                if here is None or when > here["updated"]:
                    self.db.execute("INSERT OR REPLACE INTO inks (meeting_id, data, updated) VALUES (?, ?, ?)", [mid, ink, when])
                    self.db.execute("DELETE FROM gone WHERE uid = ?", [key])
                    updated += here is not None and here["data"] != ink
            self._settle_trash()
        return {"added": added, "updated": updated, "deleted": deleted}

    # ------------------------------------------------------------ 백업

    def backup(self, dest: str | Path) -> None:
        target = sqlite3.connect(str(dest))
        try:
            self.db.backup(target)
        finally:
            target.close()

    def is_empty(self) -> bool:
        return not any(self.db.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in SCHEMA)

    def backup_dir(self) -> Path | None:
        return self.path.parent / "backups" if self.path else None

    def auto_backup(self, keep: int = AUTO_BACKUPS, again: bool = False) -> Path | None:
        """하루에 한 번, 자료 폴더의 backups 에 사본을 남긴다. 오래된 것은 keep 개만 두고 지운다. again 이면 오늘 것이 있어도 지금 자료로 바꾼다."""
        folder = self.backup_dir()
        if folder is None or self.is_empty():
            return None
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"worknote_{datetime.now():%Y%m%d}.db"
        if target.exists() and not again:
            return None
        part = target.with_suffix(".part")
        part.unlink(missing_ok=True)                # 쓰다 만 것이 남아 있으면 그 위에 쓰지 못한다
        self.backup(part)
        part.replace(target)
        for old in sorted(folder.glob("worknote_????????.db"))[:-keep]:
            old.unlink(missing_ok=True)
        return target

    def keep_copy(self, label: str) -> Path | None:
        """자료를 크게 바꾸기 직전의 사본을 backups 에 '복원 전_날짜_시각.db' 처럼 남긴다."""
        folder = self.backup_dir()
        if folder is None or self.is_empty():
            return None
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{label}_{datetime.now():%Y%m%d_%H%M%S}.db"
        self.backup(target)
        for old in sorted(folder.glob(f"{label}_????????_??????.db"))[:-COPIES]:
            old.unlink(missing_ok=True)
        return target

    def backups(self) -> list[dict]:
        """backups 폴더의 백업 파일들 (새것부터). 자동 백업과 '복원 전'·'합치기 전' 사본."""
        folder = self.backup_dir()
        if folder is None or not folder.is_dir():
            return []
        found = []
        for path in folder.glob("*.db"):
            try:
                info = path.stat()
            except OSError:
                continue
            found.append({"name": path.name, "size": info.st_size, "mtime": info.st_mtime,
                          "auto": path.name.startswith("worknote_")})
        return sorted(found, key=lambda b: -b["mtime"])

    def restore(self, data: bytes) -> dict[str, int]:
        """백업 파일의 내용으로 지금 자료를 통째로 바꾼다. 바꾸기 전의 자료는 backups 에 남긴다.

        서무비서 백업이 아니거나 망가진 파일이면 ValueError (지금 자료는 그대로).
        """
        if not data.startswith(b"SQLite format 3\0"):
            raise ValueError("서무비서 백업 파일(.db)이 아닙니다.")
        with tempfile.TemporaryDirectory() as tmp:
            incoming = Path(tmp) / "in.db"
            incoming.write_bytes(data)
            source = sqlite3.connect(str(incoming))
            try:
                try:
                    tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                    sound = source.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                except sqlite3.DatabaseError:
                    raise ValueError("백업 파일이 망가져 읽을 수 없습니다.") from None
                if not sound:
                    raise ValueError("백업 파일이 망가져 읽을 수 없습니다.")
                if not {"notes", "contacts", "meetings"} <= tables:
                    raise ValueError("서무비서 백업 파일(.db)이 아닙니다.")
                self.keep_copy("복원 전")
                gone = [(r["uid"], r["tbl"]) for r in self.db.execute("SELECT uid, tbl FROM gone")]
                kept = {k: self.get_setting(k) for k in ("backup_to", "backup_to_at", "backup_to_error")}      # 백업할 곳은 옛 백업의 것으로 되돌리지 않는다
                source.backup(self.db)
            finally:
                source.close()
        self._ensure_schema()
        for k, v in kept.items():
            self.set_setting(k, v)
        with self.db:                               # 지웠다가 백업으로 되살린 것은 지금 고친 것으로 친다. 아니면 다른 기기와 합칠 때 다시 지워진다
            for uid, table in gone:
                if table in SCHEMA:
                    self.db.execute(f"UPDATE {table} SET updated = ? WHERE uid = ?", [now(), uid])
                else:
                    self.db.execute("UPDATE inks SET updated = ? WHERE meeting_id = (SELECT id FROM meetings WHERE uid = ?)",
                                    [now(), uid.removeprefix("ink:")])
        return {t: self.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in SCHEMA}
