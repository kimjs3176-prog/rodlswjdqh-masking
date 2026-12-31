# SPDX-License-Identifier: AGPL-3.0-or-later
"""화면(웹 페이지)과 자료 사이를 잇는 작은 서버.

이 컴퓨터 안(127.0.0.1)에서만 열리고, 실행할 때마다 새로 만드는 암호(token)를 아는 창만 쓸 수 있다.
다른 웹사이트나 같은 네트워크의 다른 PC 에서는 자료를 읽거나 파일을 열 수 없다.
"""

from __future__ import annotations

import base64
import contextlib
import hmac
import json
import os
import secrets
import socket
import sqlite3
import string
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__, autostart, company, dock, doctools, dragout, duplicates, excelfiles, filesearch, forms, hangul, hangulcom, merge, minutes, mirror, moving, organize, preview, receipts, remind, sheets, updates
from .store import INT_COLUMNS, SCHEMA, Store, data_dir, format_phone, now

WEB = Path(__file__).parent / "web"
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8"}
WINDOW_LIMIT = 90                              # 이만큼(초) 소식이 없는 창은 닫힌 것으로 본다 (가려진 창은 1분에 한 번만 소식을 보낸다)
MAX_BODY = 20 * 1024 * 1024
MAX_RECEIVE = 300 * 1024 * 1024             # 끌어다 놓은 파일 하나
MAX_RESTORE = 1024 * 1024 * 1024              # 백업 파일은 손글씨가 쌓이면 수백 MB 가 된다. 프로그램이 만든 백업은 언제나 되돌릴 수 있어야 한다
MAX_MOVE = 200 * 1024 * 1024                  # 옮기기 파일은 손글씨까지 전부 들어 있어 더 크게 받는다
# 두 창에서 함께 고쳤을 때 잃으면 안 되는 글과 그 이름
KEEP_TEXT = {"notes": {"title": "제목", "body": "내용"}, "actions": {"task": "할 일", "owner": "담당"},
             "contacts": {"name": "이름", "org": "소속", "dept": "부서", "position": "직위", "mobile": "휴대전화", "phone": "전화", "email": "이메일", "memo": "메모"},
             "meetings": {"title": "회의명", "place": "장소", "attendees": "참석자", "agenda": "안건", "content": "회의 내용", "decisions": "결정 사항"}}
QUERY_BODY = {"excel_save", "excel_keep"}                     # 파일 내용은 그대로, 나머지 값은 주소로 받는 기능
RAW_BODY = {"import_contacts", "restore", "merge"}      # JSON 이 아니라 파일 내용을 그대로 받는 기능
PERIOD_DAYS = {"today": 1, "week": 7, "month": 31, "year": 366}


class ApiError(Exception):
    """화면에 그대로 보여 줄 오류."""


def open_path(path: str) -> None:
    """파일이나 폴더를 연결된 프로그램으로 연다."""
    if sys.platform == "win32":
        os.startfile(path)                               # noqa: S606
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reveal(path: str) -> None:
    """탐색기에서 그 파일이 있는 폴더를 열고 파일을 골라 둔다."""
    if sys.platform == "win32":
        # 목록으로 넘기면 이름에 쉼표가 든 파일을 탐색기가 잘못 읽는다. 따옴표로 싼 한 줄로 넘긴다.
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    else:
        open_path(os.path.dirname(path))


class Api:
    def __init__(self, store: Store, token: str | None = None):
        self.store = store
        self.token = token or secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.mirroring = threading.Lock()
        self.job: dict | None = None
        self.index = filesearch.Index()
        self.jobs = doctools.Jobs()
        self.dupes = duplicates.Finder()
        self.receipts = receipts.Reader()
        self.excel = excelfiles.Desk((store.path.parent if store.path else data_dir()) / "excel")
        self.cutter, self.dragger = moving.cut, dragout.drag_files
        self.last_seen = time.monotonic()
        self.bye_at: float | None = None       # 마지막 창이 닫히며 알려 온 시각
        self.windows: dict[str, float] = {}    # 열린 창마다 마지막 소식 (두 번 실행하면 창이 둘이 된다)
        self.closed: set[str] = set()          # 닫힌다고 알려 온 창
        self.notice = ""                        # 켤 때 생긴 일(자료 복구 등)을 화면에 한 번 알린다
        self.opener, self.revealer = open_path, reveal      # 시험할 때 바꿔 끼운다
        self.web_opener = webbrowser.open
        self.updates = updates                              # 시험할 때 바꿔 끼운다
        self.reminder, self.autostart = remind.Reminder(), autostart
        self.hangul, self.hangul_app = hangul, hangulcom     # 시험할 때 바꿔 끼운다
        self.dock = dock.Dock(self._docked)
        self.release: updates.Release | None = None         # 마지막으로 확인한 새 버전
        self.update: dict = {"state": "idle"}               # 내려받는 중인 업데이트의 상태
        self.restart_to: Path | None = None                 # 업데이트를 마쳤으면 다시 켤 exe (app.run 이 본다)

    # ------------------------------------------------------------ 자료

    def do_boot(self, _):
        with self.lock:
            data = {t: self.store.all(t) for t in SCHEMA}
            data["settings"] = {r["key"]: r["value"] for r in self.store.db.execute("SELECT key, value FROM settings")}
        if not data["settings"].get("file_folders"):
            data["settings"]["file_folders"] = "\n".join(filesearch.default_folders())
        data["version"] = __version__
        data["today"] = date.today().isoformat()
        data["file_types"] = {k: list(v) for k, v in filesearch.TYPES.items()}
        data["remind_ok"] = self.reminder.ready()
        data["autostart_ok"] = self.autostart.ready()
        data["dock_ok"] = self.dock.ready()
        data["hangul_ok"] = self.hangul.ready()
        data["native_drag"] = sys.platform == "win32"
        data["pdf_ok"] = filesearch.PDF_OK
        data["data_path"] = str(self.store.path or "")
        data["backup_dir"] = str(self.store.backup_dir() or "")
        data["forms"] = self._forms(data["settings"])
        data["notice"] = self.notice
        self.notice = ""
        with self.lock:
            data["ink_pages"] = self.store.ink_pages()                        # 한 번만 보여 준다
        return data

    def _forms(self, settings: dict) -> dict:
        """서식 목록과 사본을 둘 폴더. 처음 켤 때는 지금 있는 서식을 모두 본 것으로 치고, 그 뒤에 늘어난 것만 새 서식이다."""
        if "seen_forms" not in settings:
            settings["seen_forms"] = json.dumps([f["file"] for f in forms.catalog()], ensure_ascii=False)
            with self.lock:
                self.store.set_setting("seen_forms", settings["seen_forms"])
        return {"list": forms.catalog(), "new": forms.new_files(settings["seen_forms"]), "folder": self._form_folder()}

    def _form_folder(self) -> str:
        with self.lock:
            return self.store.get_setting("form_folder") or forms.default_folder()

    def _table(self, body) -> str:
        table = body.get("table")
        if table not in SCHEMA:
            raise ApiError("알 수 없는 자료입니다.")
        return table

    def _values(self, table: str, body) -> dict:
        values = body.get("values") or {}
        if not isinstance(values, dict) or set(values) - set(SCHEMA[table]):
            raise ApiError("알 수 없는 항목입니다.")
        for key, value in values.items():
            if isinstance(value, bool) or not isinstance(value, int if key in INT_COLUMNS else str):
                raise ApiError("값의 모양이 맞지 않습니다.")
        if table == "contacts":
            for key in ("mobile", "phone"):
                if isinstance(values.get(key), str):
                    values[key] = format_phone(values[key])
        return values

    def do_add(self, body):
        table = self._table(body)
        with self.lock:
            if body.get("after") and table == "actions":        # 반복하는 일을 끝내며 다음 것을 넣는다. 두 창에서 끝내도 하나만 생기게
                done = self.store.get(table, int(body["after"]))
                if done is None or done["done"]:
                    raise ApiError("다른 창에서 이미 끝내거나 지운 일입니다.")
            return self.store.get(table, self.store.add(table, **self._values(table, body)))

    def do_update(self, body):
        table = self._table(body)
        with self.lock:
            row = self.store.get(table, int(body["id"]))
            if row is None:
                raise ApiError("이미 지워진 항목입니다.")
            if body.get("uid") and body["uid"] != row["uid"]:      # 다른 창에서 백업을 되살려 번호가 다른 항목을 가리킨다
                raise ApiError("다른 창에서 자료가 바뀌었습니다. 적은 글을 복사해 두고 이 창을 다시 열어 주세요.")
            values = self._values(table, body)
            kept = self._keep_other(table, row, values, body.get("before"))
            self.store.update(table, int(body["id"]), **values)
            return {**self.store.get(table, int(body["id"])), **({"kept": kept} if kept else {})}

    def _keep_other(self, table: str, row: dict, values: dict, before) -> dict | None:
        """이 창이 알던 글(before)과 저장된 글이 다르면 다른 창에서 그사이 고친 것이다. 덮기 전에 그 글을 새 메모로 남긴다."""
        lost = {}
        for key, was in before.items() if isinstance(before, dict) else ():
            old, new = row.get(key), values.get(key)
            if key in KEEP_TEXT.get(table, {}) and isinstance(old, str) and isinstance(new, str) and isinstance(was, str) \
                    and old.strip() and old != was and format_phone(was) != old and old.strip() not in new:
                lost[key] = old
        if not lost:
            return None
        names, title = KEEP_TEXT[table], str(row.get("title") or row.get("name") or row.get("task") or "").strip()[:40]
        text = lost["body"] if list(lost) == ["body"] else "\n".join(f"{names[k]}: {v}" for k, v in lost.items())
        return self.store.get("notes", self.store.add("notes", title=f"다른 창에서 고친 내용{f' ({title})' if title else ''}", body=text, color="orange"))

    def do_delete(self, body):
        table = self._table(body)
        with self.lock:
            self.store.delete(table, int(body["id"]), keep=body.get("keep") is not False)
        return {}

    def do_trashed(self, _):
        with self.lock:
            return {"items": self.store.trash()}

    def do_untrash(self, body):
        """지운 항목을 되살린다. 되살린 것과 딸린 할 일을 돌려준다."""
        with self.lock:
            try:
                table, new_id = self.store.untrash(str(body.get("uid", "")))
            except ValueError as e:
                raise ApiError(str(e)) from None
            return {"table": table, "rec": self.store.get(table, new_id),
                    "actions": self.store.actions(new_id) if table == "meetings" else [],
                    "ink_pages": self.store.ink_pages(new_id).get(new_id, 0) if table == "meetings" else 0}

    def do_empty_trash(self, body):
        with self.lock:
            self.store.empty_trash(str(body.get("uid") or ""))
        return {}

    def do_setting(self, body):
        with self.lock:
            self.store.set_setting(str(body["key"]), str(body["value"]))
        return {}

    def _docked(self, options: dict) -> None:
        with self.lock:
            self.store.set_setting("dock", json.dumps(options))

    def do_dock(self, body):
        """창을 화면 한쪽에 붙이고 비치는 정도를 정한다. mark 는 창을 찾으려고 제목 끝에 잠깐 붙인 표시."""
        options, mark = body.get("options"), str(body.get("mark") or "")
        if not isinstance(options, dict) or len(mark) < 6:
            raise ApiError("값의 모양이 맞지 않습니다.")
        try:
            got = self.dock.set(options, mark, body.get("boot") is True)
        except ValueError as e:
            raise ApiError(str(e)) from e
        if not got.get("other"):                # 창을 하나 더 연 것이면 먼저 붙은 창의 설정을 건드리지 않는다
            self._docked(got)
        return {"dock": got}

    def do_show(self, _):
        """서무비서를 다시 켰을 때: 숨은 패널이 있으면 새 창 대신 그것을 부른다."""
        return {"shown": self.dock.show()}

    def do_dock_state(self, _):
        return {"dock": self.dock.options, "live": self.dock.live()}

    def do_remind(self, body):
        """기한 알림 켜기·끄기. at 은 'HH:MM', 끌 때는 빈 글."""
        at = str(body.get("at") or "")
        if at and not remind.good_time(at):
            raise ApiError("알릴 시각을 확인해 주세요.")
        if not self.reminder.ready():
            raise ApiError("기한 알림은 Windows 용 서무비서(exe)에서만 됩니다.")
        got = self.reminder.turn(at)
        if at and not (got["logon"] or got["daily"]):
            raise ApiError("시작 프로그램과 작업 스케줄러가 모두 막혀 있어 켜지 못했습니다. 회사의 보안 정책일 수 있습니다.")
        with self.lock:
            self.store.set_setting("remind", at)
        return got

    def do_autostart(self, body):
        """윈도우를 시작할 때 켜기. on 이 없으면 지금 어떤지만 알려 준다."""
        if not self.autostart.ready():
            if "on" in body:
                raise ApiError("자동 실행은 Windows 용 서무비서(exe)에서만 됩니다.")
            return {"on": False}
        if "on" not in body:
            return {"on": self.autostart.is_on()}
        want = body["on"] is True
        if self.autostart.turn(want) != want:
            raise ApiError(f"시작 프로그램이 막혀 있어 {'켜지' if want else '끄지'} 못했습니다. 회사의 보안 정책일 수 있습니다.")
        return {"on": want}

    def do_remind_test(self, _):
        if self.store.path:
            today = date.today()
            self.reminder.test(remind.message(remind.pending(self.store.path, today), today))
        return {}

    def do_next_meeting(self, body):
        with self.lock:
            try:
                new = self.store.next_meeting(int(body["id"]), str(body.get("date", "")))
            except KeyError:
                raise ApiError("이미 지워진 회의록입니다.") from None
            return {"meeting": self.store.get("meetings", new), "actions": self.store.all("actions")}

    def do_meeting_text(self, body):
        with self.lock:
            return {"text": self.store.meeting_text(int(body["id"]))}

    # ------------------------------------------------------------ 회의록 손글씨와 정리

    MAX_INK = 8 * 1024 * 1024

    def do_ink_get(self, body):
        with self.lock:
            return {"data": self.store.ink(int(body["id"]))}

    def do_ink_set(self, body):
        data = body.get("data") or ""
        if not isinstance(data, str) or len(data) > self.MAX_INK:
            raise ApiError("손글씨가 너무 큽니다. 쪽을 나눠 새 회의록에 적어 주세요.")
        if data:
            try:
                pages = json.loads(data).get("pages")
            except (ValueError, AttributeError):
                pages = None
            if not isinstance(pages, list):
                raise ApiError("손글씨를 저장하지 못했습니다.")
            if not any(pages):
                data = ""                       # 다 지웠으면 손글씨를 없앤다
        with self.lock:
            if self.store.get("meetings", int(body["id"])) is None:
                raise ApiError("이미 지워진 회의록입니다.")
            self.store.set_ink(int(body["id"]), data)
            return {"pages": self.store.ink_pages(int(body["id"])).get(int(body["id"]), 0)}

    def do_organize(self, body):
        """적은 글을 규칙으로 나눈다 (인터넷을 쓰지 않음)."""
        return organize.organize_text(str(body.get("text") or ""))

    def do_ai_status(self, _):
        return {"sdk": organize.sdk_ok(), "has_key": bool(organize.saved_key() or os.environ.get("ANTHROPIC_API_KEY")),
                "model": organize.MODEL}

    def do_ai_key(self, body):
        key = str(body.get("key") or "").strip()
        if key and (len(key) > 300 or not key.isprintable() or " " in key):
            raise ApiError("API 키 모양이 아닙니다. 복사한 키를 그대로 붙여 넣어 주세요.")
        organize.save_key(key)
        return self.do_ai_status(None)

    # ------------------------------------------------------------ 기업조회 (공공데이터포털)

    def do_company_status(self, _):
        return {"has_key": bool(company.saved_key())}

    def do_company_key(self, body):
        key = str(body.get("key") or "").strip()
        if key and (not 20 <= len(key) <= 400 or not key.isascii() or not key.isprintable() or " " in key):
            raise ApiError("인증키 모양이 아닙니다. 공공데이터포털의 '일반 인증키'를 그대로 붙여 넣어 주세요.")
        company.save_key(key)
        return self.do_company_status(None)

    def do_company_page(self, body):
        """활용신청 화면을 브라우저로 연다 (정해 둔 두 주소만)."""
        url = company.KEY_PAGES.get(str(body.get("which")))
        if url is None:
            raise ApiError("없는 화면입니다.")
        self.web_opener(url)
        return {}

    def do_company_lookup(self, body):
        """사용자가 '조회'를 눌렀을 때만 부른다. 적은 상호·번호만 보낸다."""
        try:
            return company.lookup(str(body.get("text") or "")[:4000], company.saved_key())
        except company.CompanyError as e:
            raise ApiError(str(e)) from None

    def do_ai_organize(self, body):
        """손글씨 그림과 적은 글을 Claude 로 정리한다. 화면이 'AI 정리'를 켜고 보낼 것을 보여 준 뒤에만 부른다."""
        images = body.get("images") or []
        if not isinstance(images, list) or not all(isinstance(i, str) for i in images):
            raise ApiError("손글씨 그림을 읽을 수 없습니다.")
        fields = body.get("fields") if isinstance(body.get("fields"), dict) else {}
        if not images and not any(str(v).strip() for v in fields.values()):
            raise ApiError("정리할 글이나 손글씨가 없습니다.")
        try:
            return organize.ai_organize(images, {k: str(v) for k, v in fields.items()}, organize.saved_key())
        except organize.OrganizeError as e:
            raise ApiError(str(e)) from None

    def do_import_contacts(self, raw: bytes):
        with self.lock:
            try:
                added, skipped = self.store.import_contacts(raw)
            except ValueError as e:
                raise ApiError(str(e)) from None
            return {"added": added, "skipped": skipped, "contacts": self.store.all("contacts")}

    def do_restore(self, raw: bytes):
        """백업 파일로 자료를 통째로 바꾼다. 화면은 이 뒤에 자료를 다시 받아 간다."""
        with self.lock:
            try:
                return {"counts": self.store.restore(raw)}
            except ValueError as e:
                raise ApiError(str(e)) from None

    def do_merge(self, raw: bytes):
        """휴대폰판(또는 다른 PC)에서 내보낸 옮기기 파일을 지금 자료에 합친다."""
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError("서무비서에서 내보낸 옮기기 파일(.json)이 아닙니다.") from None
        with self.lock:
            try:
                return {"result": self.store.merge_data(data)}
            except ValueError as e:
                raise ApiError(str(e)) from None

    def do_backups(self, _):
        """자동으로 남긴 백업 목록 (새것부터)."""
        with self.lock:
            return {"backups": self.store.backups()}

    def mirror(self, force: bool = False) -> None:
        """자동 백업을 고른 폴더에도 남긴다 (하루에 한 번. 못 남겼으면 다음에 다시). 느린 네트워크 드라이브일 수 있어 자료를 잠그지 않고 옮겨 적는다."""
        with self.mirroring:
            with self.lock:
                folder, at, failed = (self.store.get_setting(k) for k in ("backup_to", "backup_to_at", "backup_to_error"))
                backups = self.store.backup_dir()
            if not folder or backups is None or (not force and not failed and at[:10] == date.today().isoformat()):
                return
            try:
                made, error = mirror.copy_out(backups, folder), ""
            except OSError as e:
                made, error = None, mirror.reason(e)
            with self.lock:
                if self.store.get_setting("backup_to") != folder:
                    return                              # 옮겨 적는 동안 다른 폴더로 바꿨다
                self.store.set_setting("backup_to_error", error)
                if made is not None:
                    self.store.set_setting("backup_to_at", now())

    def do_data_folder(self, _):
        """자료 파일이 있는 폴더를 탐색기로 연다."""
        if self.store.path:
            self.opener(str(Path(self.store.path).parent))
        return {}

    def do_backup_to(self, body):
        """백업을 함께 남길 폴더를 정하고 바로 한 번 남겨 본다. path 가 비면 그만 남긴다. 이미 남긴 파일은 지우지 않는다."""
        path = str(body.get("path") or "")
        with self.lock:
            own = [p for p in (self.store.path and self.store.path.parent, self.store.backup_dir()) if p]
            if path and any(os.path.realpath(path) == os.path.realpath(p) for p in own):
                raise ApiError("자료가 있는 폴더입니다. 다른 드라이브나 USB 의 폴더를 골라 주세요.")
            if path != self.store.get_setting("backup_to"):
                self.store.set_setting("backup_to_at", "")
            self.store.set_setting("backup_to", path)
            self.store.set_setting("backup_to_error", "")
            if path:
                try:
                    self.store.auto_backup(again=True)
                except (OSError, sqlite3.Error):
                    raise ApiError("백업을 만들지 못했습니다. 디스크에 빈 자리가 있는지 확인해 주세요.") from None
        if path:
            self.mirror(force=True)
        with self.lock:
            return {"settings": {k: self.store.get_setting(k) for k in ("backup_to", "backup_to_at", "backup_to_error")}}

    def do_restore_saved(self, body):
        """자동으로 남긴 백업 가운데 하나로 되돌린다."""
        with self.lock:
            known = {b["name"] for b in self.store.backups()}
            name = str(body.get("name", ""))
            if name not in known:
                raise ApiError("그 백업 파일이 없습니다.")
            try:
                return {"counts": self.store.restore((self.store.backup_dir() / name).read_bytes())}
            except (ValueError, OSError) as e:
                raise ApiError(str(e)) from None

    # ------------------------------------------------------------ 파일 찾기

    @staticmethod
    def _since(body) -> float | None:
        days = PERIOD_DAYS.get(body.get("period"))
        if days == 1:
            return datetime.combine(date.today(), datetime.min.time()).timestamp()
        return time.time() - days * 86400 if days else None

    @staticmethod
    def _folders(body) -> list[str]:
        folders = [f for f in body.get("folders", []) if isinstance(f, str) and os.path.isdir(f)]
        if not folders:
            raise ApiError("찾을 폴더가 없습니다. 폴더를 먼저 추가하세요.")
        return folders

    def do_find(self, body):
        """색인에서 이름으로 바로 찾는다 (글자를 칠 때마다 부른다)."""
        self.index.ensure(self._folders(body), refresh=bool(body.get("refresh")))
        return self.index.find(text=str(body.get("text", "")), exts=tuple(body.get("exts") or ()), since=self._since(body),
                               sort=str(body.get("sort") or "new"), limit=max(1, min(int(body.get("limit") or 200), 2000)))

    def do_search(self, body):
        """폴더를 직접 훑으며 파일 내용까지 찾는다 (오래 걸릴 수 있어 조금씩 받아 간다)."""
        folders = self._folders(body)
        since = self._since(body)
        self.do_stop(None)
        job = self.job = {"id": secrets.token_hex(6), "hits": [], "done": False, "progress": filesearch.Progress()}

        def work():
            try:
                for hit in filesearch.search(folders, text=str(body.get("text", "")), exts=tuple(body.get("exts") or ()),
                                             since=since, content=bool(body.get("content")),
                                             recursive=body.get("recursive", True), progress=job["progress"]):
                    job["hits"].append({"path": hit.path, "name": hit.name, "folder": hit.folder, "size": hit.size,
                                        "mtime": hit.mtime, "where": hit.where, "snippet": hit.snippet})
            finally:
                job["done"] = True

        threading.Thread(target=work, daemon=True).start()
        return {"job": job["id"]}

    def do_poll(self, body):
        job = self.job
        if not job or job["id"] != body.get("job"):
            return {"hits": [], "done": True, "scanned": 0, "stale": True}
        done = job["done"]                      # 먼저 읽어야 끝난 뒤 들어온 결과를 놓치지 않는다
        hits = job["hits"][int(body.get("from", 0)):]
        progress = job["progress"]
        return {"hits": hits, "done": done, "scanned": progress.scanned, "truncated": progress.truncated, "cloud": progress.cloud,
                "stopped": progress.stop.is_set(), "limit": filesearch.MAX_HITS}

    def do_stop(self, _):
        if self.job:
            self.job["progress"].stop.set()
        return {}

    # ------------------------------------------------------------ 지우기 (휴지통으로)

    def do_trash(self, body):
        """파일 하나를 휴지통으로 옮긴다."""
        path = self._existing(body)
        if not os.path.isfile(path):
            raise ApiError("파일만 지울 수 있습니다.")
        if self._own(path):
            raise ApiError("서무비서가 자료를 두는 폴더의 파일이라 지우지 않았습니다.")
        try:
            self.dupes.trash(path)
        except OSError as e:
            raise ApiError(f"{e.strerror or e}.") from None
        self.index.forget([path])
        return {}

    # ------------------------------------------------------------ 옮기기

    def _movable(self, body) -> str:
        path = self._existing(body)
        if not os.path.isfile(path):
            raise ApiError("파일만 옮길 수 있습니다.")
        if self._own(path):
            raise ApiError("서무비서가 자료를 두는 폴더의 파일이라 옮기지 않았습니다.")
        return path

    def do_move(self, body):
        """파일을 다른 폴더로. 같은 이름이 있으면 옮기지 않고 taken 을 돌려준다 (number 면 번호를 붙인다)."""
        path = self._movable(body)
        try:
            new = moving.move_file(path, str(body.get("folder") or ""), bool(body.get("number")))
        except moving.NameTaken:
            return {"taken": True}
        except OSError as e:
            raise ApiError(f"{e.strerror or e}.") from None
        self.index.moved(path, new)
        return {"path": new}

    def do_cut(self, body):
        """탐색기에 붙여 넣어 옮기도록 클립보드에 올린다."""
        try:
            paths = [self._movable({"path": p}) for p in body.get("paths") or [body.get("path")]]
            self.cutter(paths, bool(body.get("copy")))
        except OSError as e:
            raise ApiError(f"{e.strerror or e}.") from None
        return {}

    def do_rename(self, body):
        path = self._movable(body)
        try:
            new = moving.rename_file(path, str(body.get("name") or ""))
        except moving.NameTaken:
            return {"taken": True}
        except OSError as e:
            raise ApiError(f"{e.strerror or e}.") from None
        if new != path:
            self.index.moved(path, new)
        return {"path": new}

    def do_drag(self, body):
        """화면에서 끌기 시작한 파일을 윈도우의 끌기로 잇는다. 놓을 때까지 답하지 않는다."""
        return {"state": self.dragger([self._movable({"path": p}) for p in body.get("paths") or []])}

    def do_open_folders(self, _):
        """탐색기에 열어 둔 폴더 (끌어 놓을 곳)."""
        return {"folders": list(dict.fromkeys(f["path"] for f in moving.open_folders()["folders"]))[:8]}

    def do_drop_target(self, _):
        """파일을 놓은 자리의 탐색기 창이 보여 주는 폴더."""
        window = moving.window_at_cursor()              # 마우스가 움직이기 전에 먼저
        return {"folders": moving.folders_under(window, moving.open_folders()) if window[1] in moving.EXPLORER else []}

    def do_gone(self, body):
        """잘라낸 파일을 탐색기에 붙여 넣었는지: 그 자리에 없으면 목록에서 뺀다."""
        gone = [str(p) for p in body.get("paths") or [] if p and not os.path.exists(str(p))]
        if gone:
            self.index.forget(gone)
        return {"gone": gone}

    def _own_folders(self) -> tuple[str, ...]:
        return tuple(str(Path(p)) for p in {self.store.path and Path(self.store.path).parent, self.store.backup_dir()} if p)

    def _own(self, path: str) -> bool:
        here = os.path.normcase(os.path.abspath(path))
        return any(here.startswith(os.path.normcase(os.path.abspath(f)) + os.sep) for f in self._own_folders())

    def do_dupes_start(self, body):
        try:
            return self.dupes.scan(self._folders(body), tuple(str(e) for e in body.get("exts") or ()), int(body.get("min_size") or 1), self._own_folders())
        except ValueError as e:
            raise ApiError(str(e)) from None

    def do_dupes_clean(self, body):
        try:
            return self.dupes.clean(list(body.get("paths") or []))
        except ValueError as e:
            raise ApiError(str(e)) from None

    def do_dupes_poll(self, body):
        r = self.dupes.poll(str(body.get("job") or ""))
        if r.get("kind") == "clean" and r["done"] and r["result"]:
            self.index.forget(r["result"]["moved"])
        return r

    def do_dupes_stop(self, _):
        self.dupes.stop()
        return {}

    # ------------------------------------------------------------ 산출내역서 · 출장 증빙

    def _save_sheet(self, make, body, name: str) -> dict:
        """엑셀 파일을 만들어 서식 사본을 두는 폴더에 새 이름으로 저장하고 연다."""
        folder = self._form_folder()
        try:
            path = str(forms.save_new(make(body), folder, name))
        except (ValueError, KeyError, TypeError):
            raise ApiError("엑셀로 만들 수 없는 내용이 있습니다. 숫자와 날짜를 확인해 주세요.") from None
        except OSError as e:
            raise ApiError(f"저장하지 못했습니다. 서식 화면에서 저장 폴더를 확인해 주세요. ({folder}) {e.strerror or ''}".strip()) from None
        opened = True
        try:
            self.opener(path)
        except OSError:
            opened = False
        return {"path": path, "opened": opened}

    def do_cost_xlsx(self, body):
        return self._save_sheet(sheets.cost_sheet, body, f"산출내역서_{str(body.get('title') or '')[:40] or date.today().isoformat()}.xlsx")

    def do_receipt_xlsx(self, body):
        pictures = self.receipts.pictures([str(i) for i in body.get("files") or []])
        return self._save_sheet(lambda b: sheets.receipt_sheet(b, pictures), body, f"출장증빙_{str(body.get('label') or '')[:40] or date.today().isoformat()}.xlsx")

    def do_receipt_add(self, body):
        try:
            return self.receipts.add(str(body.get("name") or ""), base64.b64decode(str(body.get("data") or ""), validate=True))
        except ValueError as e:
            raise ApiError(str(e) if isinstance(e, receipts.ReceiptError) else "파일을 읽지 못했습니다.") from None

    def do_receipt_poll(self, _):
        return {"files": self.receipts.state()}

    def do_receipt_drop(self, body):
        self.receipts.drop(str(body.get("id") or ""))
        return {}

    def do_receipt_table(self, body):
        """이용내역 파일(엑셀·CSV)을 탭으로 나눈 글로."""
        try:
            return {"text": receipts.table_text(str(body.get("name") or ""), base64.b64decode(str(body.get("data") or ""), validate=True))}
        except ValueError as e:
            raise ApiError(str(e) if isinstance(e, receipts.ReceiptError) else "파일을 읽지 못했습니다.") from None

    def _existing(self, body) -> str:
        path = str(body.get("path", ""))
        if not path or not os.path.exists(path):
            raise ApiError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
        return path

    def do_open(self, body):
        try:
            self.opener(self._existing(body))
        except OSError as e:
            raise ApiError(f"열 수 없습니다. {e}") from None
        return {}

    def do_reveal(self, body):
        self.revealer(self._existing(body))
        return {}

    def do_dirs(self, body):
        """폴더 고르기 창에 보여 줄 하위 폴더 목록. path 가 비면 시작 자리(드라이브·자주 쓰는 폴더)."""
        path = str(body.get("path") or "")
        if not path:
            roots = [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")] if sys.platform == "win32" else ["/"]
            places = [str(Path.home()), *filesearch.default_folders()]
            return {"path": "", "parent": None, "dirs": [{"name": p, "path": p} for p in dict.fromkeys(places + roots)]}
        if not os.path.isdir(path):
            raise ApiError("폴더를 찾을 수 없습니다.")
        dirs = []
        try:
            for entry in sorted(os.scandir(path), key=lambda e: e.name.casefold()):
                try:
                    if entry.is_dir() and not filesearch._is_hidden(entry):
                        dirs.append({"name": entry.name, "path": entry.path})
                except OSError:
                    continue
        except OSError:
            raise ApiError("이 폴더는 열 권한이 없습니다.") from None
        stripped = path.rstrip("\\/")
        parent = os.path.dirname(stripped)
        if not stripped or parent == stripped or not os.path.splitdrive(stripped)[1]:      # 맨 위(/ 또는 C:\)
            parent = ""
        return {"path": os.path.normpath(path), "parent": parent, "dirs": dirs}

    # ------------------------------------------------------------ 문서 도구 (용량 줄이기, 개인정보 가리기)

    @staticmethod
    def _exts(body) -> tuple[str, ...]:
        exts = tuple(str(e).lower() for e in body.get("exts") or () if str(e).startswith("."))
        return exts or (".hwpx",)

    def do_doc_folder(self, body):
        """폴더 고르기 창에 보여 줄 하위 폴더와 맞는 파일. recursive 면 하위 폴더의 파일까지 모두."""
        path = str(body.get("path") or "")
        if not os.path.isdir(path):
            raise ApiError("폴더를 찾을 수 없습니다.")
        files = doctools.list_folder(path, self._exts(body), recursive=bool(body.get("recursive")))
        return {"files": files, "truncated": len(files) >= doctools.MAX_FILES}

    def do_doc_files(self, body):
        """경로 목록 중 있는 파일의 정보 (파일 찾기에서 넘겨받을 때)."""
        out = []
        for path in body.get("paths") or []:
            if isinstance(path, str) and os.path.isfile(path) and path.lower().endswith(self._exts(body)):
                out.append(doctools.file_info(path))
        return {"files": out}

    def do_doc_locate(self, body):
        files = [f for f in body.get("files") or [] if isinstance(f, dict)][:500]
        folders = [f for f in body.get("folders") or [] if isinstance(f, str) and os.path.isdir(f)] or filesearch.default_folders()
        paths = doctools.locate(self.index, folders, files)
        return {"files": [doctools.file_info(p) if p else None for p in paths]}

    def do_doc_receive(self, raw, name="", mtime=0.0):
        """위치를 찾지 못한 놓은 파일의 내용을 받아 사본으로 둔다."""
        try:
            path = doctools.receive(raw, name, mtime)
        except ValueError as e:
            raise ApiError(str(e)) from None
        return {"file": doctools.file_info(path), "folder": os.path.dirname(path)}

    def do_doc_start(self, body):
        if self.update.get("state") in ("downloading", "restarting"):       # 업데이트가 끝나면 다시 켜져 처리가 끊긴다
            raise ApiError("업데이트하는 중입니다. 프로그램이 다시 열린 뒤에 해 주세요.")
        try:
            return self.jobs.start(str(body.get("tool") or ""), list(body.get("paths") or []), dict(body.get("options") or {}),
                                   dict(body.get("files") or {}))
        except ValueError as e:
            raise ApiError(str(e)) from None

    def do_doc_poll(self, body):
        return self.jobs.poll(str(body.get("job") or ""))

    def do_doc_page(self, body):
        """쪽 미리보기: 검사한 PDF 한 쪽의 그림과 찾은 자리."""
        try:
            return self.jobs.page(str(body.get("path") or ""), int(body.get("page") or 0), int(body.get("width") or 900),
                                  str(body.get("password") or ""), str(body.get("stamp") or ""))
        except ValueError as e:
            raise ApiError(str(e)) from None

    def do_edit_open(self, body):
        """PDF 편집 창: 쪽마다의 크기."""
        return self._edit(body, lambda e, path, password: {**e.info(path, password), "stamp": doctools._stamp(path)})

    def do_edit_page(self, body):
        """PDF 편집 창: 쪽 그림."""
        return self._edit(body, lambda e, path, password: e.picture(path, password, int(body.get("page") or 0), int(body.get("turn") or 0) // 90 * 90, int(body.get("width") or 900)))

    def do_edit_lines(self, body):
        """PDF 편집 창: 고칠 수 있는 글줄."""
        return self._edit(body, lambda e, path, password: {"lines": e.lines(path, password, int(body.get("page") or 0), int(body.get("turn") or 0) // 90 * 90)})

    @staticmethod
    def _edit(body, run):
        try:
            from . import editpdf
        except ImportError:
            raise ApiError("이 실행 환경에서는 PDF 를 편집할 수 없습니다.") from None
        try:
            with filesearch._pdf_lock:
                return run(editpdf, str(body.get("path") or ""), str(body.get("password") or ""))
        except editpdf.Locked as e:
            return {"locked": str(e)}
        except ValueError as e:
            raise ApiError(str(e)) from None
        except Exception as e:                  # noqa: BLE001 — 망가진 PDF
            raise ApiError(f"이 PDF 를 읽지 못했습니다. ({type(e).__name__})") from None

    def do_photo_look(self, body):
        """사진을 스캔본으로: 원본과 찾은 모서리, 보정한 모습."""
        from . import photoscan

        path = str(body.get("path") or "")
        if not path.lower().endswith(photoscan.EXTS):
            raise ApiError("이 기능에서 다룰 수 없는 파일입니다.")
        try:
            return photoscan.look(path, body.get("corners"), body.get("crop", True) is not False, str(body.get("mode") or ""), int(body.get("turn") or 0))
        except ValueError as e:
            raise ApiError(str(e)) from None

    def do_image_open(self, body):
        """이미지 편집 창: 처음 모습."""
        return self._image(body, lambda e, path, steps, images: {**e.look(path, [], {}), "stamp": doctools._stamp(path)})

    def do_image_look(self, body):
        """이미지 편집 창: 지금까지 고친 모습."""
        return self._image(body, lambda e, path, steps, images: e.look(path, steps, images))

    def do_image_corners(self, body):
        """이미지 편집 창: 종이의 네 모서리와 접힌 선 찾기."""
        return self._image(body, lambda e, path, steps, images: e.corners(path, steps, images, body.get("fold")))

    def do_image_save(self, body):
        """고친 그림을 원본 옆에 '이름_편집' 으로 저장한다. 원본은 그대로다."""
        def run(e, path, steps, images):
            if body.get("stamp") != doctools._stamp(path):
                raise ValueError("편집하는 사이 원본 파일이 바뀌었습니다. 목록에서 뺐다가 다시 넣어 주세요.")
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                pdf = body.get("format") == "pdf"
                with filesearch._pdf_lock if pdf else contextlib.nullcontext():
                    made = e.save(path, steps, images, str(body.get("format") or ""), int(body.get("side") or 0), tmp)
                src = Path(path)
                saved = doctools._keep_new([made["file"]], src, f"{src.stem}_편집")[0]
            return {"output": str(saved), "name": saved.name, "size": saved.stat().st_size, "width": made["width"], "height": made["height"]}

        return self._image(body, run)

    @staticmethod
    def _image(body, run):
        from . import imageedit

        path = str(body.get("path") or "")
        if not path.lower().endswith(imageedit.EXTS):
            raise ApiError("이 기능에서 다룰 수 없는 파일입니다.")
        try:
            if not os.path.isfile(path):
                raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
            return run(imageedit, path, body.get("steps") or [], dict(body.get("images") or {}))
        except ValueError as e:
            raise ApiError(str(e)) from None
        except MemoryError:
            raise ApiError("그림이 너무 커서 메모리가 모자랍니다. 다른 프로그램을 닫고 다시 해 주세요.") from None

    def do_doc_stop(self, _):
        self.jobs.stop()
        return {}

    # ------------------------------------------------------------ 서식

    def do_form_copy(self, body):
        """서식의 사본을 저장 폴더에 만들고, open 이면 한글로 연다. 보관함의 원본은 그대로다."""
        folder = self._form_folder()
        try:
            path = str(forms.make_copy(str(body.get("file") or ""), folder))
        except KeyError:
            raise ApiError("없는 서식입니다.") from None
        except OSError as e:
            raise ApiError(f"저장하지 못했습니다. 저장 폴더를 확인해 주세요. ({folder}) {e.strerror or ''}".strip()) from None
        return {"path": path, "opened": bool(body.get("open")) and self._open_new(path)}

    def _open_new(self, path: str) -> bool:
        try:
            self.opener(path)
            return True
        except OSError:                         # 한글이 없는 PC: 파일은 남았으니 화면이 그렇게 알린다
            return False

    def do_meeting_hwpx(self, body):
        """회의록을 한글 문서로 만들어 서식 저장 폴더에 두고 연다."""
        with self.lock:
            meeting, actions = self.store.get("meetings", int(body["id"])), self.store.actions(int(body["id"]))
        if meeting is None:
            raise ApiError("없는 회의록입니다.")
        folder = self._form_folder()
        try:
            path = str(forms.save_new(minutes.make(meeting, actions), folder, minutes.file_name(meeting)))
        except OSError as e:
            raise ApiError(f"저장하지 못했습니다. 저장 폴더를 확인해 주세요. ({folder}) {e.strerror or ''}".strip()) from None
        return {"path": path, "opened": self._open_new(path)}

    def do_hangul_where(self, _):
        """작성 도우미의 글이 들어갈 한글 문서."""
        return {"name": self.hangul.where()}

    def do_hangul_paste(self, body):
        """화면이 방금 복사한 글(text)을 한글의 커서 자리에 넣는다."""
        text = body.get("text")
        if not isinstance(text, str) or not text:
            raise ApiError("넣을 글이 없습니다.")
        try:
            return {"name": self.hangul.paste(text)}
        except hangul.HangulError as e:
            raise ApiError(str(e)) from e

    def do_hangul_take(self, _):
        """한글에서 고른 글을 가져온다."""
        try:
            return {"text": self.hangul.take()}
        except hangul.HangulError as e:
            raise ApiError(str(e)) from e

    def _in_hangul(self, work, *args):
        try:
            return work(*args)
        except hangul.HangulError as e:
            raise ApiError(str(e)) from e

    def do_hangul_run(self, body):
        """한글의 기능(합계, 셀 너비 같게 …)을 커서 자리에 차례로 실행한다."""
        names = body.get("names")
        if not isinstance(names, list) or not 0 < len(names) <= 20:
            raise ApiError("실행할 기능을 골라 주세요.")
        self._in_hangul(self.hangul_app.run, [str(n) for n in names])
        return {}

    def do_hangul_text(self, _):
        return self._in_hangul(self.hangul_app.whole_text)

    def do_hangul_link(self, _):
        return self._in_hangul(self.hangul_app.link)

    def do_hangul_find(self, body):
        text = str(body.get("text") or "")
        if not text or len(text) > 200 or set(text) & set("^\n\r"):
            raise ApiError("찾을 글이 없습니다.")
        self._in_hangul(self.hangul_app.find, text, str(body.get("document") or ""))
        return {}

    def do_merge_fields(self, body):
        """양식에 적힌 {{이름}} 칸."""
        path = self._existing(body)
        try:
            return {"fields": merge.fields(path), "name": os.path.basename(path)}
        except (ValueError, OSError) as e:
            raise ApiError(str(e)) from None

    def do_merge_make(self, body):
        """명단의 줄마다 한 부씩 만든다. copies: [{name, values}]"""
        path, copies = self._existing(body), body.get("copies")
        if not isinstance(copies, list) or not all(isinstance(c, dict) and isinstance(c.get("values"), dict) and all(isinstance(v, str) for v in c["values"].values()) for c in copies):
            raise ApiError("명단을 다시 확인해 주세요.")
        try:
            return merge.make(path, [{"name": str(c.get("name") or ""), "values": c["values"]} for c in copies])
        except ValueError as e:
            raise ApiError(str(e)) from None
        except OSError as e:
            raise ApiError(f"양식이 있는 폴더에 저장하지 못했습니다. {e.strerror or ''}".strip()) from None

    def do_hangul_replace(self, body):
        """문서 전체에서 찾아 바꾸기. pairs: [[찾을 글, 바꿀 글], …]"""
        pairs = body.get("pairs")
        if not isinstance(pairs, list) or not 0 < len(pairs) <= 300 or not all(
                isinstance(p, list) and len(p) == 2 and all(isinstance(t, str) and len(t) <= 200 and not set(t) & set("^\n\r") for t in p) and p[0] for p in pairs):
            raise ApiError("바꿀 글을 다시 확인해 주세요.")
        return {"done": self._in_hangul(self.hangul_app.replace, pairs, str(body.get("document") or ""))}

    def do_hangul_table(self, body):
        rows, right = body.get("rows"), body.get("right", [])
        if not isinstance(rows, list) or not rows or not all(isinstance(r, list) and r and len(r) == len(rows[0]) and all(isinstance(c, str) for c in r) for r in rows) or not isinstance(right, list):
            raise ApiError("표에 넣을 내용이 없습니다.")
        if len(rows) * len(rows[0]) > hangulcom.MAX_CELLS:
            raise ApiError(f"한 번에 {hangulcom.MAX_CELLS}칸까지 넣을 수 있습니다. ‘표 복사’를 누른 뒤 한글에 붙여 넣으세요.")
        self._in_hangul(self.hangul_app.table, rows, right, bool(body.get("head")))
        return {}

    def do_form_save_all(self, body):
        folder = str(body.get("folder") or "")
        if not os.path.isdir(folder):
            raise ApiError("폴더를 찾을 수 없습니다.")
        try:
            return {**forms.save_all([str(f) for f in body.get("files") or []], folder), "folder": folder}
        except KeyError:
            raise ApiError("없는 서식입니다.") from None

    # ------------------------------------------------------------ 엑셀

    def _excel(self, run, *args):
        try:
            return run(*args)
        except excelfiles.ExcelError as e:
            raise ApiError(str(e)) from None
        except OSError as e:
            raise ApiError(f"엑셀 자료 폴더를 쓰지 못했습니다. {e.strerror or ''}".strip()) from None

    def do_excel_save(self, raw, query, _window=""):
        return self._excel(self.excel.save, query.get("path", ""), raw, float(query.get("mtime") or 0), query.get("force") == "1")

    def do_excel_keep(self, raw, query, window=""):
        self._excel(self.excel.keep, query.get("id", ""), query.get("name", ""), raw, window)
        return {}

    def do_excel_drop(self, body):
        self._excel(self.excel.drop, str(body.get("id") or ""))
        return {}

    def do_excel_recovery(self, _):
        now = time.monotonic()
        return {"list": self.excel.recovery({w for w, seen in self.windows.items() if now - seen < WINDOW_LIMIT})}

    def do_excel_recents(self, _):
        return {"list": self.excel.recents()}

    def do_excel_forget(self, _):
        self._excel(self.excel.forget)
        return {}

    def do_excel_settings(self, body):
        return self._excel(self.excel.settings, body.get("change") if isinstance(body.get("change"), dict) else None)

    def do_excel_traces(self, _):
        return self._excel(self.excel.traces)

    def do_excel_purge(self, _):
        self._excel(self.excel.purge)
        return {}

    def do_excel_old_copies(self, body):
        return {"count": self._excel(self.excel.old_copies, str(body.get("path") or ""), body.get("remove") is True)}

    def do_excel_backups(self, _):
        self.opener(self._excel(self.excel.backup_folder))
        return {}

    def do_excel_exists(self, body):
        """저장하기 전에: 고른 폴더에 같은 이름이 있는지."""
        folder = str(body.get("folder") or "")
        if not os.path.isdir(folder):
            raise ApiError("폴더를 찾을 수 없습니다.")
        name = forms.safe_name(str(body.get("name") or ""))
        path = os.path.join(folder, name)
        return {"path": path, "name": name, "exists": os.path.lexists(path)}

    # ------------------------------------------------------------ 새 버전 (업데이트)

    def do_update_check(self, _):
        result, self.release = self.updates.check()
        return result

    def do_update_page(self, _):
        """릴리스 페이지를 기본 브라우저로 연다 (파이썬으로 실행 중이거나 직접 받을 때)."""
        self.web_opener(self.release.url if self.release else updates.RELEASES_URL)
        return {}

    def do_update_start(self, _):
        exe = self.updates.current_exe()
        if exe is None:
            raise ApiError("파이썬으로 실행 중이라 직접 업데이트할 수 없습니다. 릴리스 페이지에서 받아 주세요.")
        if self.release is None:
            raise ApiError("먼저 새 버전을 확인해 주세요.")
        with self.lock:
            if self.update.get("state") == "downloading":
                return self.update
            if self.dupes.busy() or self.receipts.busy():
                raise ApiError("중복 파일이나 영수증을 처리하고 있습니다. 끝난 뒤 업데이트해 주세요.")
            if self.jobs.busy():
                raise ApiError("문서를 처리하고 있습니다. 끝난 뒤 업데이트해 주세요.")
            release = self.release
            state = self.update = {"state": "downloading", "pct": 0, "error": "", "version": release.version}

        def work():
            try:
                path = self.updates.download(release, exe.parent, progress=lambda f: state.update(pct=int(f * 100)))
                self.updates.install(path, exe)
            except self.updates.UpdateError as e:
                state.update(state="error", error=str(e))
                return
            except Exception as e:             # noqa: BLE001 — 인터넷이 끊김 등
                state.update(state="error", error=f"내려받지 못했습니다. ({getattr(e, 'reason', None) or e})")
                return
            state.update(state="restarting", pct=100)
            time.sleep(1.5)                     # 화면이 '다시 여는 중'을 받아 갈 틈
            self.restart_to = exe               # app.run 이 자료를 닫고 새 exe 를 켠다

        threading.Thread(target=work, daemon=True).start()
        return state

    def do_update_poll(self, _):
        return self.update

    # ------------------------------------------------------------ 미리보기 (파일 찾기)

    def do_preview(self, body):
        try:
            return preview.info(str(body.get("path") or ""))
        except preview.PreviewError as e:
            raise ApiError(str(e)) from None

    def do_mask_kinds(self, _):
        """가릴 수 있는 항목. 마스킹 엔진(PyMuPDF)이 없는 실행 환경이면 available 이 거짓."""
        try:
            return {"available": True, "kinds": doctools.mask_kinds(), "exts": list(doctools.MASK_EXTS),
                    "previous": doctools.old_masker_settings()}
        except ImportError:
            return {"available": False, "kinds": [], "exts": []}

    # ------------------------------------------------------------ 창이 살아 있는지

    def alive(self, window: str = "", ping: bool = False) -> None:
        """창에서 소식이 왔다. 닫힌다는 신호 뒤에 온 소식이면(새로 고침, 다른 창) 그 신호는 없던 일로 한다."""
        if window in self.closed:
            if not ping:                        # 닫히며 보낸 마지막 저장이 신호보다 늦게 왔을 뿐이다
                return
            self.closed.discard(window)
        self.last_seen = time.monotonic()
        self.bye_at = None
        if window:
            self.windows[window] = self.last_seen

    def woke(self, now: float) -> None:
        """PC 가 잠들었다 깨어났다. 그동안의 침묵은 세지 않는다."""
        self.last_seen = now
        self.windows = dict.fromkeys(self.windows, now)
        if self.bye_at is not None:
            self.bye_at = now

    def do_ping(self, _):
        return {"version": __version__}

    def do_bye(self, body):
        window, now = str(body.get("window") or ""), time.monotonic()
        self.windows.pop(window, None)
        if window:
            self.closed.add(window)
        if not any(now - seen < WINDOW_LIMIT for seen in self.windows.values()):     # 다른 창이 남아 있으면 끝내지 않는다
            self.bye_at = now
        return {}

    # ------------------------------------------------------------ 내려받기

    def download(self, name: str) -> tuple[str, bytes]:
        with self.lock:
            if name == "contacts.csv":
                return f"연락처_{date.today():%Y%m%d}.csv", self.store.contacts_csv()
            if name == "contacts.vcf":
                return f"연락처_{date.today():%Y%m%d}.vcf", self.store.contacts_vcf()
            if name == "move.json":
                return f"서무비서_옮기기_{date.today():%Y%m%d}.json", json.dumps(self.store.export_data(), ensure_ascii=False).encode("utf-8")
            if name == "backup.db":
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / "b.db"
                    self.store.backup(target)
                    return f"서무비서_백업_{date.today():%Y%m%d}.db", target.read_bytes()
        if name == "ledger.xlsx":                       # 개인정보 가리기 처리 대장 (따로 있던 PDF-Masker 의 대장을 이어서 쓴다)
            return f"마스킹_처리대장_{date.today():%Y%m%d}.xlsx", doctools.ledger_xlsx()[1]
        raise ApiError("없는 파일입니다.")


class Handler(BaseHTTPRequestHandler):
    api: Api
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True              # 머리와 본문을 나눠 보내도 기다리지 않게. 없으면 요청마다 40ms 쯤 늦는다

    def log_message(self, *_):                  # 창 없는 exe 에서는 적을 곳이 없다
        pass

    def _send(self, status: int, body: bytes, mime: str, headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        try:
            out = json.dumps(data, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError:              # 깨진 글자가 든 파일 이름. \u 로 적으면 화면이 그대로 돌려보낼 수 있다
            out = json.dumps(data).encode("ascii")
        self._send(status, out, "application/json; charset=utf-8")

    def _allowed(self, token: str) -> bool:
        """이 서버 주소로 직접 온 요청이고 암호가 맞는지. (다른 사이트가 주소를 속여 부르는 것을 막는다)"""
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return False
        return hmac.compare_digest(token.encode(), self.api.token.encode())

    def do_GET(self):                           # noqa: N802
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        token = (query.get("t") or [""])[0]
        if url.path == "/":
            if not self._allowed(token):
                return self._send(403, "서무비서 프로그램을 실행해서 열어 주세요.".encode(), MIME[".txt"])
            self.api.alive()
            try:
                page = (WEB / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", self.api.token)
            except OSError:                             # 임시 폴더가 지워졌다: 빈 화면 대신 할 일을 알리고, 다시 켤 수 있게 끝낸다
                self.api.bye_at = time.monotonic()
                return self._send(500, "서무비서의 화면 파일을 읽지 못했습니다. 이 창을 닫고 10초 뒤에 서무비서를 다시 실행해 주세요. 적어 둔 자료는 그대로 있습니다.".encode(), MIME[".txt"])
            return self._send(200, page.encode("utf-8"), MIME[".html"], {
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"})
        if url.path.startswith("/download/"):
            if not self._allowed(token):
                return self._send(403, b"", MIME[".txt"])
            try:
                plain = url.path.rsplit("/", 1)[1]             # 한글 이름을 못 읽는 프로그램이 쓸 이름
                name, data = self.api.download(plain)
            except ApiError:
                return self._send(404, b"", MIME[".txt"])
            from urllib.parse import quote

            return self._send(200, data, "application/octet-stream",
                              {"Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"})
        if url.path == "/excel-file":                   # 엑셀 메뉴로 열 파일이나 임시로 보관한 작업의 내용
            if not self._allowed(token):
                return self._send(403, b"", MIME[".txt"])
            try:
                if query.get("kept"):
                    return self._send(200, self.api.excel.kept(query["kept"][0]), "application/octet-stream")
                data, mtime, _ = self.api.excel.read((query.get("path") or [""])[0])
            except excelfiles.ExcelError as e:
                return self._json({"error": str(e)}, 400)
            return self._send(200, data, "application/octet-stream", {"X-Mtime": repr(mtime)})
        if url.path == "/preview":                      # 미리보기 그림 (PDF 쪽, 그림 파일, 문서 속 미리보기 그림)
            if not self._allowed(token):
                return self._send(403, b"", MIME[".txt"])
            try:
                page = int((query.get("page") or ["0"])[0])
                width = int((query.get("w") or ["900"])[0])
                mime, data = preview.image((query.get("path") or [""])[0], page, width)
            except (ValueError, OSError):           # PreviewError 도 ValueError
                return self._send(404, b"", MIME[".txt"])
            return self._send(200, data, mime)
        if url.path == "/receipt":                      # 붙인 영수증 그림
            data = self.api.receipts.picture((query.get("id") or [""])[0]) if self._allowed(token) else None
            return self._send(200, data, "image/png" if data[:4] == b"\x89PNG" else "image/jpeg") if data else self._send(404, b"", MIME[".txt"])
        if url.path == "/form":                         # 서식 미리보기 그림
            if not self._allowed(token):
                return self._send(403, b"", MIME[".txt"])
            try:
                data = forms.preview((query.get("file") or [""])[0], int((query.get("page") or ["0"])[0]))
            except (KeyError, ValueError, OSError):
                return self._send(404, b"", MIME[".txt"])
            return self._send(200, data, "image/png")
        target = (WEB / url.path.lstrip("/")).resolve()
        if WEB.resolve() in target.parents and target.is_file() and target.suffix in MIME:
            only_here = {"Content-Security-Policy": "frame-ancestors 'self'"} if target.suffix == ".html" else None      # 다른 사이트가 우리 화면을 끼워 넣지 못하게
            return self._send(200, target.read_bytes(), MIME[target.suffix], only_here)
        self._send(404, b"", MIME[".txt"])

    def _drain(self):
        """거절한 뒤 보내던 본문을 잠깐 받아 버린다. 받지 않고 끊으면 거절하는 답까지 함께 사라질 수 있다."""
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(1)
            until = time.monotonic() + 5
            while time.monotonic() < until and self.rfile.read1(1 << 16):
                pass
        except OSError:
            pass

    def do_POST(self):                          # noqa: N802
        url = urlsplit(self.path)
        # 창이 닫힐 때 보내는 신호(sendBeacon)는 머리글을 붙일 수 없어 주소로 암호를 받는다
        token = self.headers.get("X-Token") or (parse_qs(url.query).get("t") or [""])[0]
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        limit = {"/api/merge": MAX_MOVE, "/api/restore": MAX_RESTORE, "/api/doc_receive": MAX_RECEIVE, **{f"/api/{n}": MAX_RECEIVE for n in QUERY_BODY}}.get(url.path, MAX_BODY)
        allowed = self._allowed(token)
        if not allowed or not 0 <= length <= limit:
            self.close_connection = True        # 본문을 읽지 않았으니 이 연결은 더 쓰지 않는다
            if allowed and length > limit:
                self._json({"error": f"파일이 너무 큽니다. ({limit >> 20}MB 까지)"}, 413)
            else:
                self._json({"error": "허용되지 않은 요청입니다."}, 403)
            return self._drain()
        raw = self.rfile.read(length)
        name = url.path.removeprefix("/api/")
        method = getattr(self.api, f"do_{name}", None) if url.path.startswith("/api/") and name.isidentifier() else None
        if method is None:
            return self._json({"error": "없는 기능입니다."}, 404)
        if name != "bye":
            self.api.alive(self.headers.get("X-Window") or "", name == "ping")     # 무엇이든 주고받고 있으면 창이 살아 있는 것이다
        try:
            if name == "doc_receive":
                query = parse_qs(url.query)
                result = method(raw, (query.get("name") or [""])[0], float((query.get("mtime") or ["0"])[0]) / 1000)
            elif name in QUERY_BODY:
                result = method(raw, {k: v[0] for k, v in parse_qs(url.query).items()}, self.headers.get("X-Window") or "")
            elif name in RAW_BODY:
                result = method(raw)
            else:
                body = json.loads(raw or b"{}")
                result = method(body if isinstance(body, dict) else {})
        except ApiError as e:
            return self._json({"error": str(e)}, 400)
        except (KeyError, TypeError, ValueError):
            return self._json({"error": "요청을 처리할 수 없습니다."}, 400)
        except Exception as e:                  # noqa: BLE001 — 답을 못 받으면 화면이 '연결 끊김'으로 잘못 안다
            return self._json({"error": f"프로그램 안에서 문제가 생겼습니다. ({type(e).__name__})"}, 500)
        self._json(result)


def make_server(store: Store, port: int = 0, token: str | None = None) -> tuple[ThreadingHTTPServer, Api]:
    api = Api(store, token)
    handler = type("BoundHandler", (Handler,), {"api": api})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server, api
