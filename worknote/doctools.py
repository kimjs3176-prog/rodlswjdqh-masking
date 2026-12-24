# SPDX-License-Identifier: AGPL-3.0-or-later
"""문서 도구: 여러 파일을 차례로 처리하는 일(용량 줄이기, 개인정보 가리기, PDF 합치기·나누기, 사진을 스캔본으로, PDF 편집)을 뒤에서 돌리고, 화면이 진행 상황을 받아 간다.

한 번에 하나의 일만 돈다 (가리기는 파일 여러 개를 여러 프로세스로 나눠 한꺼번에 처리한다). 화면은 start 로 일을 맡기고 poll 로 파일마다의 상태를 받아 가며,
stop 으로 멈춘다. 용량 줄이기는 바로 멈추고(결과 파일을 만들지 않는다), 가리기는 처리 중이던 파일까지 마친다.
"""

from __future__ import annotations

import base64
import math
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Callable

from . import bindpdf, editpdf, photoscan, shrink

MAX_FILES = 2000


def list_folder(path: str, exts: tuple[str, ...], recursive: bool = False) -> list[dict]:
    """폴더 안에서 확장자가 맞는 파일 (숨김·임시 파일 제외)."""
    found: list[dict] = []
    stack = [path]
    while stack and len(found) < MAX_FILES:
        folder = stack.pop()
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name.casefold())
        except OSError:
            continue
        subdirs = []
        for entry in entries:
            name = entry.name
            if name.startswith((".", "~$")):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    subdirs.append(entry.path)
                elif entry.is_file() and name.lower().endswith(exts):
                    found.append(file_info(entry.path, entry.stat()))
            except OSError:
                continue
        if recursive:
            stack.extend(reversed(subdirs))
    return found[:MAX_FILES]


def file_info(path: str, st: os.stat_result | None = None) -> dict:
    st = st or os.stat(path)
    return {"path": path, "name": os.path.basename(path), "folder": os.path.dirname(path), "size": st.st_size, "mtime": st.st_mtime}


def _shrink(path: str, options: dict, progress: Callable[[int, str], None], cancel: threading.Event, job: dict) -> dict:
    target = options.get("target_mb")
    chosen = {"preset": str(options.get("preset") or "standard"), "target_mb": float(target) if target else None,
              "skip_small": bool(options.get("skip_small", True))}
    if path.lower().endswith(".pdf"):
        return shrink.as_dict(_shrink_pdf(path, progress, cancel, job, **chosen))
    return shrink.as_dict(shrink.shrink_file(path, progress=progress, cancel=cancel, **chosen))


def _shrink_pdf(path: str, progress: Callable[[int, str], None], cancel: threading.Event, job: dict, **chosen) -> shrink.ShrinkResult:
    """망가진 PDF 가 프로그램까지 끝내지 않도록 따로 띄운 프로세스에서 줄이고, 다 되면 결과 파일을 제자리에 둔다."""
    from pdf_masker import workers

    from . import shrink_pdf
    from .filesearch import _pdf_lock

    if not os.path.isfile(path):
        raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
    progress(0, "문서를 확인하는 중")
    pool = job["pool"] = _start_pool(1)         # 프로그램을 끝낼 때 close 가 멈춘다
    if pool is None:
        with _pdf_lock:                         # 이 프로그램 안에서 할 때는 PDF 를 한 번에 하나만 다룬다
            return shrink.shrink_file(path, progress=progress, cancel=cancel, **chosen)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            made, log = Path(tmp) / "out.pdf", Path(tmp) / "progress"
            task = pool.submit(shrink_pdf.work, path, str(made), chosen, str(log))
            while not wait([task], timeout=0.3).done:
                if cancel.is_set():
                    raise shrink.Cancelled("멈췄습니다. 원본은 그대로입니다.")
                try:
                    pct, _, message = log.read_text(encoding="utf-8").partition("\n")
                    progress(int(pct), message)
                except (OSError, ValueError):
                    pass                        # 아직 적지 않았거나 적는 중
            result = task.result()
            if cancel.is_set():
                raise shrink.Cancelled("멈췄습니다. 원본은 그대로입니다.")
            if result.output:
                result.output = shrink.default_output(Path(path))
                shrink.save(made.read_bytes(), result.output)
            return result
    except BrokenProcessPool:
        raise ValueError("이 PDF 를 처리하다 멈췄습니다. 손상된 파일일 수 있습니다. 원본은 그대로입니다.") from None
    finally:
        job["pool"] = None
        workers.terminate(pool)


def _bind(job: dict, items: list[dict], specs: list[dict], every: int, name: str) -> dict:
    """합치기 한 번, 또는 파일 하나 나누기."""
    from pdf_masker import workers

    from .filesearch import _pdf_lock
    from .forms import _copy_new, safe_name

    first = Path(specs[0]["path"])
    single = len(specs) == 1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        log, made = Path(tmp) / "progress", Path(tmp) / "out"
        made.mkdir()
        call = (bindpdf.split, specs[0], every, str(made), str(log)) if every else (bindpdf.join, specs, str(made / "out.pdf"), str(log))
        if job["pool"] is None:
            job["pool"] = _start_pool(1)        # 여러 파일을 나눌 때는 이어서 쓴다. 다 하면 _bind_all 이 멈춘다
        if job["pool"] is None:
            with _pdf_lock:
                result = call[0](*call[1:])
        else:
            try:
                task = job["pool"].submit(*call)
                while not wait([task], timeout=0.2).done:
                    if job["cancel"].is_set():
                        workers.terminate(job["pool"])         # 쓰던 파일을 놓아야 임시 폴더가 지워진다
                        job["pool"] = None
                        raise shrink.Cancelled
                    try:
                        pct, _, message = log.read_text(encoding="utf-8").partition("\n")
                        for item in items:
                            item["pct"], item["message"] = int(pct), message
                    except (OSError, ValueError):
                        pass
                result = task.result()
            except BrokenProcessPool:
                workers.terminate(job["pool"])
                job["pool"] = None
                raise ValueError("처리하다 멈췄습니다. 손상된 파일이 있는 것 같습니다. 원본은 그대로입니다.") from None
        if job["cancel"].is_set():
            raise shrink.Cancelled
        try:
            n = 1
            if every:
                while True:                     # 이미 있는 폴더에는 섞지 않는다
                    folder = first.with_name(f"{first.stem}_나눔" + (f" ({n})" if n > 1 else ""))
                    try:
                        folder.mkdir()
                        break
                    except FileExistsError:
                        n += 1
                try:
                    for file in result["files"]:
                        _copy_new(made / file, folder / file)
                except OSError:
                    shutil.rmtree(folder, ignore_errors=True)      # 방금 만든 폴더. 일부만 남기지 않는다
                    raise
                return {**result, "output": str(folder), "name": folder.name, "folder": True, "files": len(result["files"])}
            whole = single and not (specs[0].get("pages") or "").strip()
            stem = safe_name(re.sub(r"\.pdf$", "", name.strip(), flags=re.I)) if name.strip() else first.stem + (
                "" if whole and first.suffix.lower() != ".pdf" else "_돌림" if whole else "_쪽고름" if single else "_합침")
            while not _copy_new(made / "out.pdf", dest := first.with_name(f"{stem}{f' ({n})' if n > 1 else ''}.pdf")):
                n += 1
            return {**result, "output": str(dest), "name": dest.name, "folder": False, "size": dest.stat().st_size}
        except OSError as e:
            raise ValueError(f"원본이 있는 폴더에 저장하지 못했습니다. 폴더에 쓸 수 있는지, 이름이 너무 길지 않은지 확인해 주세요. ({e.strerror or e})") from None


def _keep_new(made: list[str], src: Path, name: str = "") -> list[Path]:
    """다 만든 파일들을 원본 옆에 '이름_스캔' 으로 둔다. 있는 파일은 덮어쓰지 않는다."""
    from .forms import _copy_new, safe_name

    stem = safe_name(re.sub(r"\.pdf$", "", name.strip(), flags=re.I)) if name.strip() else f"{src.stem}_스캔"
    out: list[Path] = []
    try:
        for i, file in enumerate(made):
            part, n = f"{stem}_{i + 1}" if len(made) > 1 else stem, 1
            while not _copy_new(Path(file), dest := src.with_name(f"{part}{f' ({n})' if n > 1 else ''}{Path(file).suffix}")):
                n += 1
            out.append(dest)
        return out
    except OSError as e:
        for dest in out:                        # 방금 만든 것. 일부만 남기지 않는다
            _drop(dest)
        raise ValueError(f"원본이 있는 폴더에 저장하지 못했습니다. 폴더에 쓸 수 있는지, 이름이 너무 길지 않은지 확인해 주세요. ({e.strerror or e})") from None


# ---------------------------------------------------------------- 개인정보 가리기 (엔진은 pdf_masker/)

MASK_EXTS = (".pdf", ".xlsx", ".xlsm", ".hwpx", ".docx", ".docm", ".pptx", ".pptm")
MAX_FINDINGS = 500          # 화면에 돌려줄 찾은 값 (건수는 모두 센다)


def mask_options(options: dict):
    """화면에서 고른 것을 마스킹 엔진의 설정으로. 모르는 종류는 버린다."""
    from pdf_masker.masker import MaskOptions
    from pdf_masker.patterns import KINDS

    def words(key: str) -> list[str]:
        value = options.get(key) or []
        if isinstance(value, str):
            value = value.splitlines()
        return [w.strip() for w in value if isinstance(w, str) and w.strip()][:200]

    kinds = options.get("kinds")
    kinds = None if kinds is None else [k for k in kinds if k in KINDS]
    return MaskOptions(kinds=kinds, keywords=words("keywords"), exceptions=words("exceptions"),
                       partial=bool(options.get("partial")), guess=bool(options.get("guess")), clear_metadata=options.get("clear_metadata", True) is not False,
                       ocr=options.get("ocr", True) is not False)


def mask_output(src: str, out_dir: str | None = None, taken: set[str] | None = None) -> Path:
    """결과 파일 이름 (이름_마스킹.확장자). 이미 있거나 이번에 쓸 이름(taken)이면 (2), (3) 을 붙여 덮어쓰지 않는다."""
    from pdf_masker.masker import default_output_path

    base = default_output_path(src, out_dir or None)
    dst, n = base, 2
    while dst.exists() or _same_key(dst) == _same_key(src) or _same_key(dst) in (taken or ()):
        dst = base.with_name(f"{base.stem}({n}){base.suffix}")
        n += 1
    return dst


def _same_key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path))).lower()


def _mask_dict(result, scanned: bool) -> dict:
    from pdf_masker.patterns import kind_label

    return {
        "scanned": scanned,
        "output": str(result.output) if result.output else "",
        "pages": result.pages, "unit": result.unit, "total": len(result.findings),
        "counts": [[kind_label(k), n] for k, n in result.counts.most_common()],
        "findings": [{"where": f.where or (f"{f.page}쪽" if f.page else ""), "kind": kind_label(f.kind), "value": f.preview}
                     for f in result.findings[:MAX_FINDINGS]],
        "ocr_pages": list(result.ocr_pages), "image_only_pages": list(result.image_only_pages),
        "ocr_error": result.ocr_error, "notes": list(result.notes), "remaining": result.remaining, "unsure": len(result.unsure), "skipped": result.skipped,
    }


def _stamp(path: str) -> str:
    """파일이 바뀌었는지 견줄 값 (고친 때와 크기)."""
    st = os.stat(path)
    return f"{st.st_mtime_ns}-{st.st_size}"


def _boxes(result) -> dict[int, list[dict]]:
    """PDF 에서 찾은 자리를 쪽(0부터)별로."""
    from pdf_masker.patterns import kind_label

    pages: dict[int, list[dict]] = {}
    for f in result.findings:
        if f.rects:
            pages.setdefault(f.page - 1, []).append({"kind": kind_label(f.kind), "value": f.preview, "rects": [[float(v) for v in r] for r in f.rects]})
    return pages


def _open_pdf(path: str, password: str):
    import pymupdf

    doc = pymupdf.open(path)
    if doc.needs_pass and not doc.authenticate(password):
        doc.close()
        raise PermissionError("암호가 걸린 PDF 입니다.")
    return doc


def _rect(value) -> list[float]:
    x0, y0, x1, y1 = (float(v) for v in value)
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)):
        raise ValueError("잘못된 영역입니다.")
    return [x0, y0, x1, y1]


def pick_overrides(path: str, picks: dict, password: str) -> dict | None:
    """쪽 미리보기에서 고른 것(뺀 자리, 더한 자리)을 엔진이 받는 모양으로.

    뺀 자리는 검사 때 준 쪽 좌표 그대로이고, 더한 자리는 보이는 쪽에 대한 비율(0~1)이라 쪽 좌표로 바꾼다.
    """
    from pdf_masker.workers import view_to_page

    pages = {int(n): p for n, p in (picks.get("pages") or {}).items() if p.get("exclude") or p.get("add")}
    if not pages:
        return None
    if picks.get("stamp") != _stamp(path):
        raise ValueError("쪽에서 가릴 곳을 고른 뒤 파일이 바뀌었습니다. 다시 검사해서 골라 주세요.")
    out = {}
    with _open_pdf(path, password) as doc:
        for number, p in pages.items():
            if not 0 <= number < doc.page_count:
                raise ValueError("파일에 없는 쪽을 골랐습니다. 다시 검사해 주세요.")
            page = doc[number]
            w, h = page.rect.width, page.rect.height
            add = [view_to_page(x0 * w, y0 * h, x1 * w, y1 * h, tuple(page.derotation_matrix), 1)
                   for x0, y0, x1, y1 in map(_rect, p.get("add") or [])]
            out[number] = {"exclude": [_rect(r) for group in p.get("exclude") or [] for r in group], "add": add}
    return out


def stale_picks(picks: dict, found: dict[int, list[dict]]) -> list[list[int]]:
    """전에 뺀 자리 중 이번 검사에서 찾은 자리와 맞지 않는 것 [쪽, 순서]. 설정을 바꿔 다시 검사하면 생긴다."""
    stale = []
    for number, p in (picks.get("pages") or {}).items():
        now = [b["rects"] for b in found.get(int(number), [])]
        stale += [[int(number), i] for i, group in enumerate(p.get("exclude") or []) if group not in now]
    return stale


def _drop(path: Path) -> bool:
    """만들다 만 결과 파일을 지운다. 다른 프로세스가 잡고 있어 못 지우면 False."""
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _start_pool(size: int):
    """일할 프로세스들. 보안 프로그램 등이 막아 켤 수 없는 PC 면 None (이 프로그램 안에서 처리한다)."""
    from pdf_masker import workers

    pool = workers.new_pool(size)
    if pool is None:
        return None
    try:
        pool.submit(os.getpid).result(timeout=60)
        return pool
    except Exception:                           # noqa: BLE001
        workers.terminate(pool)
        return None


def _mask_error(e: Exception, password: str) -> dict:
    """마스킹 엔진의 오류를 화면에 보여 줄 말로."""
    if isinstance(e, PermissionError) and "암호" in str(e):
        return {"error": "암호가 맞지 않습니다. 다시 넣어 주세요." if password else "암호가 걸린 PDF 입니다. ‘암호 넣기’를 눌러 주세요.", "locked": True}
    if isinstance(e, FileNotFoundError):
        return {"error": "파일이 없습니다. 옮겨졌거나 지워졌는지 확인해 주세요."}
    if isinstance(e, PermissionError):
        return {"error": "파일을 열거나 저장할 수 없습니다. 다른 프로그램에서 열려 있으면 닫고, 저장할 폴더에 쓸 수 있는지 확인해 주세요."}
    if isinstance(e, ValueError):
        return {"error": str(e)}
    return {"error": f"처리하지 못했습니다. ({type(e).__name__}: {e})"}


def old_masker_settings() -> dict:
    """따로 있던 PDF-Masker 에서 쓰던 설정 (처음 한 번 이어받는다)."""
    from pdf_masker.patterns import KINDS
    from pdf_masker.settings import load_settings

    data = load_settings()
    out: dict = {k: data[k].replace("\n", ", ") for k in ("keywords", "exceptions", "out_dir") if isinstance(data.get(k), str) and data[k].strip()}
    out |= {new: data[k] for k, new in (("partial", "partial"), ("clear_meta", "clear_metadata"), ("ocr", "ocr")) if isinstance(data.get(k), bool)}
    if isinstance(data.get("kinds"), dict):
        out["kinds"] = [k for k in KINDS if data["kinds"].get(k)]
    return out


def mask_kinds() -> list[list]:
    """화면에 보여 줄 가릴 항목 [코드, 이름, 기본으로 켤지]."""
    from pdf_masker.patterns import DEFAULT_OFF, KINDS

    return [[k, v, k not in DEFAULT_OFF] for k, v in KINDS.items()]


def ledger_xlsx() -> tuple[int, bytes]:
    import tempfile

    from pdf_masker.settings import export_ledger

    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "ledger.xlsx"
        rows = export_ledger(target)
        return rows, target.read_bytes()


TOOLS: dict[str, tuple[str, ...]] = {"shrink": (".hwpx", ".pdf"), "scan": MASK_EXTS, "mask": MASK_EXTS, "bind": bindpdf.EXTS, "photo": photoscan.EXTS, "edit": (".pdf",)}


class Jobs:
    def __init__(self):
        self.job: dict | None = None
        self.lock = threading.Lock()
        self.boxes: dict[str, dict] = {}        # 검사한 PDF 에서 찾은 자리 (쪽 미리보기에 쓴다)

    def start(self, tool: str, paths: list[str], options: dict, files: dict | None = None) -> dict:
        """files: 파일마다 다른 것 {경로: {"password": 암호, "picks": 쪽에서 고른 것}}. 암호는 어디에도 적지 않는다."""
        if tool not in TOOLS:
            raise ValueError("없는 기능입니다.")
        paths = [p for p in dict.fromkeys(str(p) for p in paths) if p]
        if not paths:
            raise ValueError("처리할 파일을 먼저 넣어 주세요.")
        if tool == "mask" and options.get("out_dir") and not os.path.isdir(str(options["out_dir"])):
            raise ValueError("저장할 폴더를 찾을 수 없습니다. 저장 위치를 다시 골라 주세요.")
        with self.lock:
            if self.job and not self.job["done"]:
                raise ValueError("다른 작업이 아직 진행 중입니다. 끝난 뒤 다시 해 주세요.")
            items = [{"path": p, "name": os.path.basename(p), "status": "대기", "pct": 0, "message": "", "result": None, "error": "", "locked": False}
                     for p in paths]
            job = self.job = {"id": secrets.token_hex(6), "tool": tool, "items": items, "done": False, "stopped": False,
                              "cancel": threading.Event(), "pool": None, "writing": {}, "result": None}

        def work():
            try:
                ready = []
                for item in items:
                    if item["path"].lower().endswith(TOOLS[tool]):
                        ready.append(item)
                    else:
                        item["status"], item["error"] = "오류", "이 기능에서 다룰 수 없는 파일입니다."
                if tool == "shrink":
                    self._shrink_all(job, ready, options)
                elif tool == "bind":
                    self._bind_all(job, ready, options, files or {})
                elif tool == "photo":
                    self._photo_all(job, ready, options, files or {})
                elif tool == "edit":
                    for item in ready[:1]:
                        self._edit(job, item, options, str((files or {}).get(item["path"], {}).get("password") or ""))
                else:
                    self._mask_all(job, ready, options, files or {})
            finally:
                for item in items:
                    if item["status"] == "대기":
                        item["status"] = "취소됨"
                    elif item["status"] == "처리 중":           # 뜻밖의 문제로 끝까지 가지 못했다
                        item["status"], item["error"] = "오류", "처리하다 멈췄습니다. 다시 해 주세요."
                job["stopped"] = job["cancel"].is_set()
                job["done"] = True

        threading.Thread(target=work, daemon=True).start()
        return {"job": job["id"]}

    @staticmethod
    def _shrink_all(job: dict, items: list[dict], options: dict) -> None:
        for item in items:
            if job["cancel"].is_set():
                return
            item["status"] = "처리 중"

            def progress(pct: int, message: str, _item=item) -> None:
                _item["pct"], _item["message"] = pct, message

            try:
                item["result"] = _shrink(item["path"], options, progress, job["cancel"], job)
                item["status"], item["pct"] = "완료", 100
            except shrink.Cancelled:
                item["status"], item["message"] = "취소됨", "멈췄습니다. 원본은 그대로입니다."
            except ValueError as e:
                item["status"], item["error"] = "오류", str(e)
            except Exception as e:              # noqa: BLE001 — 한 파일이 실패해도 나머지는 계속한다
                item["status"], item["error"] = "오류", f"처리하지 못했습니다. ({type(e).__name__}: {e})"

    @staticmethod
    def _bind_all(job: dict, items: list[dict], options: dict, files: dict) -> None:
        """PDF 합치기(모두를 하나로)·나누기(파일마다). 결과가 다 되면 원본 옆에 새 이름으로 둔다."""
        every = int(options.get("every") or 0)
        specs = [{"path": i["path"], **{k: (files.get(i["path"]) or {}).get(k) for k in ("pages", "turn", "password")}} for i in items]
        if len(items) < len(job["items"]) and not every:
            return                              # 다룰 수 없는 파일이 섞였다. 빠진 채로 합치지 않는다
        try:
            for part in ([[i] for i in range(len(items))] if every else [list(range(len(items)))]):
                if job["cancel"].is_set():
                    return
                mine = [items[i] for i in part]
                for item in mine:
                    item["status"], item["pct"], item["message"] = "처리 중", 0, "읽는 중"
                try:
                    done = _bind(job, mine, [specs[i] for i in part], every, str(options.get("name") or ""))
                except shrink.Cancelled:
                    for item in mine:
                        item["status"], item["message"] = "취소됨", "멈췄습니다. 원본은 그대로입니다."
                    return
                except bindpdf.BindError as e:
                    for n, item in enumerate(mine):
                        bad = n == e.index
                        item.update(status="오류" if bad else "취소됨", error=e.message if bad else "", locked=bad and e.locked)
                except Exception as e:          # noqa: BLE001 — 한 파일이 실패해도 나머지는 계속한다
                    for item in mine:
                        item["status"], item["error"] = "오류", str(e) if isinstance(e, ValueError) else f"처리하지 못했습니다. ({type(e).__name__}: {e})"
                else:
                    for item in mine:
                        item["status"], item["pct"], item["result"] = "완료", 100, done
                    job["result"] = done
        finally:
            if job["pool"]:
                from pdf_masker import workers

                workers.terminate(job["pool"])
                job["pool"] = None

    @staticmethod
    def _edit(job: dict, item: dict, options: dict, password: str) -> None:
        """편집 창에서 고친 PDF 하나를 새 파일로."""
        from pdf_masker import workers

        from .filesearch import _pdf_lock

        path = item["path"]
        item["status"], item["pct"], item["message"] = "처리 중", -1, "저장하는 중"
        try:
            if not os.path.isfile(path):
                raise ValueError("파일을 찾을 수 없습니다. 옮기거나 지운 것 같습니다.")
            if options.get("stamp") != _stamp(path):
                raise ValueError("편집하는 사이 원본 파일이 바뀌었습니다. 목록에서 뺐다가 다시 넣어 주세요.")
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                made = Path(tmp) / "out.pdf"
                call = editpdf.save, path, password, list(options.get("pages") or []), dict(options.get("images") or {}), str(made)
                job["pool"] = _start_pool(1)
                try:
                    if job["pool"] is None:
                        with _pdf_lock:
                            done = call[0](*call[1:])
                    else:
                        task = job["pool"].submit(*call)
                        while not wait([task], timeout=0.2).done:
                            if job["cancel"].is_set():
                                raise shrink.Cancelled
                        done = task.result()
                finally:
                    if job["pool"]:
                        workers.terminate(job["pool"])
                        job["pool"] = None
                if job["cancel"].is_set():
                    raise shrink.Cancelled
                saved = _keep_new([str(made)], Path(path), f"{Path(path).stem}_편집")[0]
            item["result"] = {**done, "output": str(saved), "name": saved.name, "size": saved.stat().st_size}
            item["status"], item["pct"] = "완료", 100
        except shrink.Cancelled:
            item["status"], item["message"] = "취소됨", "멈췄습니다. 원본은 그대로입니다."
        except BrokenProcessPool:
            item["status"], item["error"] = "오류", "처리하다 멈췄습니다. 손상된 파일인 것 같습니다. 원본은 그대로입니다."
        except Exception as e:                  # noqa: BLE001
            item["status"], item["locked"] = "오류", isinstance(e, editpdf.Locked)
            item["error"] = str(e) if isinstance(e, ValueError) else f"처리하지 못했습니다. ({type(e).__name__}: {e})"

    @staticmethod
    def _photo_all(job: dict, items: list[dict], options: dict, files: dict) -> None:
        """사진을 스캔본으로. 여러 장을 한꺼번에 보정하고, 다 된 것만 원본 옆에 새 이름으로 둔다."""
        from pdf_masker import workers

        output = options.get("output") if options.get("output") in photoscan.OUTPUTS else "pdf"
        whole = output == "pdf"                 # 모두 묶어 PDF 하나로. 한 장이라도 빠지면 만들지 않는다
        if whole and len(items) < len(job["items"]):
            return
        common = {k: options.get(k) for k in ("mode", "crop")}

        def fail(item: dict, e: Exception) -> None:
            item["status"], item["error"] = "오류", str(e) if isinstance(e, ValueError) else f"처리하지 못했습니다. ({type(e).__name__}: {e})"

        def stop_all() -> None:
            for item in items:
                if item["status"] in ("대기", "처리 중"):
                    item["status"], item["message"] = "취소됨", "멈췄습니다. 원본은 그대로입니다."

        def bind(pictures: list[str], dest: Path) -> None:
            if job["pool"] is None:
                from .filesearch import _pdf_lock

                with _pdf_lock:
                    photoscan.bind(pictures, str(dest))
                return
            task = job["pool"].submit(photoscan.bind, pictures, str(dest))
            while not wait([task], timeout=0.2).done:
                if job["cancel"].is_set():
                    raise shrink.Cancelled
            task.result()

        def keep(item: dict, made: dict, folder: Path) -> None:
            """파일 하나의 결과를 원본 옆에 둔다."""
            src, pictures = Path(item["path"]), made["files"]
            if output == "each":
                bind(pictures, folder / "out.pdf")
                pictures = [str(folder / "out.pdf")]
            saved = _keep_new(pictures, src)
            item["result"] = {"output": str(saved[0]), "name": saved[0].name, "files": len(saved), "pages": made["pages"],
                              "cropped": made["cropped"], "size": sum(p.stat().st_size for p in saved)}
            item["status"], item["pct"] = "완료", 100

        size = min(len(items), workers.worker_count()) if items else 0
        done: dict[str, dict] = {}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folders = {}
            for n, item in enumerate(items):
                folders[item["path"]] = Path(tmp) / f"{n:04}"
                folders[item["path"]].mkdir()

            def call(item: dict) -> tuple:
                extra = files.get(item["path"]) or {}
                return item["path"], {**common, "corners": extra.get("corners"), "turn": extra.get("turn")}, str(folders[item["path"]])

            def finish(item: dict, made: dict) -> None:
                done[item["path"]] = made
                if whole:
                    item["message"] = "다른 사진을 기다리는 중"
                else:
                    keep(item, made, folders[item["path"]])

            queue = list(items)
            try:
                job["pool"] = _start_pool(size) if items else None
                if items and job["pool"] is None:       # 프로세스를 띄울 수 없는 PC
                    for item in queue:
                        if job["cancel"].is_set():
                            return stop_all()
                        item["status"], item["pct"], item["message"] = "처리 중", -1, "보정하는 중"
                        try:
                            finish(item, photoscan.work(*call(item)))
                        except Exception as e:  # noqa: BLE001
                            fail(item, e)
                    queue = []
                running: dict = {}
                while queue or running:
                    if job["cancel"].is_set():
                        return stop_all()
                    try:
                        while queue and len(running) < size:
                            item = queue[0]
                            try:
                                running[job["pool"].submit(photoscan.work, *call(item))] = item
                            except (RuntimeError, OSError):
                                raise BrokenProcessPool from None
                            queue.pop(0)
                            item["status"], item["pct"], item["message"] = "처리 중", -1, "보정하는 중"
                        for future in wait(running, timeout=0.2, return_when=FIRST_COMPLETED).done:
                            try:
                                made = future.result()
                                finish(running[future], made)
                            except (BrokenProcessPool, shrink.Cancelled):
                                raise
                            except Exception as e:      # noqa: BLE001 — 한 장이 실패해도 나머지는 계속한다
                                fail(running[future], e)
                            del running[future]
                    except BrokenProcessPool:           # 메모리가 모자라는 등으로 프로세스가 죽었다. 하나씩 다시 한다
                        workers.terminate(job["pool"])
                        job["pool"] = None
                        if job["cancel"].is_set():
                            return stop_all()
                        left = list(running.values())
                        running = {}
                        if size == 1 and left:
                            fail(left.pop(0), ValueError("이 사진을 처리하다 멈췄습니다. 너무 크거나 망가진 것 같습니다."))
                        for item in left:
                            item["status"], item["message"] = "대기", ""
                        queue, size = left + queue, 1
                        if queue:
                            job["pool"] = _start_pool(1)
                            if job["pool"] is None:
                                for item in queue:
                                    fail(item, ValueError("처리하다 멈췄습니다. 프로그램을 다시 켠 뒤 해 주세요."))
                                queue = []
                if not whole:
                    return
                if len(done) < len(items):              # 빠진 채로 묶지 않는다
                    for item in items:
                        if item["status"] == "처리 중":
                            item["status"], item["message"] = "취소됨", ""
                    return
                if job["cancel"].is_set():
                    return stop_all()
                for item in items:
                    item["message"] = "PDF 로 묶는 중"
                dest = Path(tmp) / "out.pdf"
                bind([p for item in items for p in done[item["path"]]["files"]], dest)
                if job["cancel"].is_set():
                    return stop_all()
                saved = _keep_new([str(dest)], Path(items[0]["path"]), str(options.get("name") or ""))[0]
                job["result"] = {"output": str(saved), "name": saved.name, "size": saved.stat().st_size, "pages": sum(m["pages"] for m in done.values())}
                for item in items:
                    item["status"], item["pct"], item["result"] = "완료", 100, {"cropped": done[item["path"]]["cropped"], "pages": done[item["path"]]["pages"]}
            except shrink.Cancelled:
                stop_all()
            except BrokenProcessPool:
                for item in items:
                    if item["status"] == "처리 중":
                        fail(item, ValueError("PDF 로 묶다 멈췄습니다. 사진 수를 줄여 다시 해 주세요."))
            except Exception as e:              # noqa: BLE001 — 묶거나 저장하지 못했다
                for item in items:
                    if item["status"] == "처리 중":
                        fail(item, e)
            finally:
                if job["pool"]:
                    workers.terminate(job["pool"])      # 쓰던 파일을 놓아야 임시 폴더가 지워진다
                    job["pool"] = None

    def _mask_all(self, job: dict, items: list[dict], options: dict, files: dict) -> None:
        """검사·가리기. 따로 띄운 프로세스에서 처리해, 그동안 이 프로그램은 멈추지 않고 파일이 여럿이면 한꺼번에 한다."""
        from pdf_masker import settings, workers
        from pdf_masker.masker import mask_file, scan_file

        from .filesearch import _pdf_lock

        scan, opts = job["tool"] == "scan", mask_options(options)
        taken: set[str] = {_same_key(i["path"]) for i in items}

        def prepare(item: dict) -> tuple | None:
            """이 파일을 처리할 함수와 인자. 시작할 수 없으면 오류를 적고 None."""
            path, extra = item["path"], files.get(item["path"]) or {}
            password = str(extra.get("password") or "")
            item["status"], item["pct"], item["message"] = "처리 중", -1, "검사 중…" if scan else "가리는 중…"
            try:
                if not os.path.isfile(path):
                    raise FileNotFoundError(path)
                item["stamp"] = _stamp(path)
                if scan:
                    return scan_file, path, opts, password or None
                overrides = None
                if extra.get("picks") and path.lower().endswith(".pdf"):
                    with _pdf_lock:
                        overrides = pick_overrides(path, extra["picks"], password)
                out = mask_output(path, options.get("out_dir"), taken)
                taken.add(_same_key(out))
                job["writing"][path] = out
                return mask_file, path, out, opts, password or None, overrides
            except Exception as e:              # noqa: BLE001
                fail(item, e)
                return None

        def fail(item: dict, e: Exception) -> None:
            out = job["writing"].pop(item["path"], None)
            if out:                             # 덜 가려진 채 '_마스킹' 이름으로 남지 않게
                _drop(out)
            item.update(_mask_error(e, str((files.get(item["path"]) or {}).get("password") or "")), status="오류")

        def finish(item: dict, result) -> None:
            path = item["path"]
            job["writing"].pop(path, None)
            data = _mask_dict(result, scan)
            if scan and path.lower().endswith(".pdf"):
                self.boxes[path] = {"stamp": item["stamp"], "pages": _boxes(result)}
                data["stamp"] = item["stamp"]
                data["stale"] = stale_picks((files.get(path) or {}).get("picks") or {}, self.boxes[path]["pages"])
            if not scan:
                settings.append_ledger(result)
            item["result"], item["status"], item["pct"] = data, "완료", 100

        def alone(item: dict, run: Callable) -> None:
            call = prepare(item)
            if not call:
                return
            try:
                result = run(*call)
            except BrokenProcessPool:
                raise
            except Exception as e:              # noqa: BLE001 — 한 파일이 실패해도 나머지는 계속한다
                fail(item, e)
            else:
                finish(item, result)

        size = min(len(items), workers.worker_count())
        pool = job["pool"] = _start_pool(size) if items else None
        queue, running = list(items), {}
        if pool is None:
            def here(fn, *args):
                with _pdf_lock:                 # MuPDF 는 여러 스레드에서 한꺼번에 쓰면 안 된다 (파일 찾기도 쓴다)
                    return fn(*args)

            for item in queue:
                if job["cancel"].is_set():
                    return
                alone(item, here)
            return
        try:
            while queue or running:
                while queue and len(running) < size and not job["cancel"].is_set():
                    item = queue.pop(0)
                    call = prepare(item)
                    if call:
                        try:
                            running[pool.submit(*call)] = item
                        except (RuntimeError, OSError):         # 풀이 망가졌다 (BrokenProcessPool 도 RuntimeError)
                            raise BrokenProcessPool from None
                if not running:
                    return
                for future in wait(running, timeout=0.2, return_when=FIRST_COMPLETED).done:
                    try:
                        result = future.result()
                    except BrokenProcessPool:
                        raise
                    except Exception as e:      # noqa: BLE001
                        fail(running.pop(future), e)
                    else:
                        finish(running.pop(future), result)
            return
        except BrokenProcessPool:               # 어떤 파일이 프로세스를 죽였다 (망가진 PDF, 메모리 부족)
            workers.terminate(pool)             # 살아 있는 것까지 멈춰야 만들다 만 파일을 지울 수 있다
            pool = None
            queue = [i for i in items if i["status"] in ("대기", "처리 중")]
            for item in queue:
                out = job["writing"].pop(item["path"], None)
                if out and _drop(out):
                    taken.discard(_same_key(out))
                item["status"] = "대기"
        finally:
            if pool:
                pool.shutdown(wait=False, cancel_futures=True)
            job["pool"] = None
        # 끝나지 않은 파일을 하나씩 다시 한다. 또 프로세스를 죽이는 파일만 오류로 두고 나머지는 마친다.
        # (이 프로그램 안에서 하면 그 파일이 서무비서까지 끝내 버린다)
        try:
            for item in queue:
                if job["cancel"].is_set():
                    return
                if job["pool"] is None:
                    job["pool"] = _start_pool(1)
                try:
                    if job["pool"] is None:
                        raise BrokenProcessPool
                    alone(item, lambda fn, *args: job["pool"].submit(fn, *args).result())
                except BrokenProcessPool:
                    if job["pool"]:
                        workers.terminate(job["pool"])
                        job["pool"] = None
                    if not job["cancel"].is_set():
                        fail(item, ValueError("이 파일을 처리하다 멈췄습니다. 파일이 망가졌거나 너무 큰 것 같습니다."))
        finally:
            if job["pool"]:
                job["pool"].shutdown(wait=False, cancel_futures=True)
                job["pool"] = None

    def page(self, path: str, number: int, width: int, password: str, stamp: str) -> dict:
        """검사한 PDF 한 쪽의 그림과 찾은 자리. 자리는 보이는 쪽에 대한 비율(0~1)로도 준다."""
        import pymupdf

        from pdf_masker.workers import page_to_view

        from .filesearch import _pdf_lock

        found = self.boxes.get(path)
        try:
            if not found or found["stamp"] != stamp or _stamp(path) != stamp:
                raise ValueError("검사한 뒤 파일이 바뀌었습니다. 다시 검사해 주세요.")
            with _pdf_lock, _open_pdf(path, password) as doc:
                number = max(0, min(number, doc.page_count - 1))
                page = doc[number]
                w, h = page.rect.width, page.rect.height
                zoom = min(max(200, min(width, 2000)) / w, 3000 / h)
                image = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
                rotation = tuple(page.rotation_matrix)
                total = doc.page_count
        except ValueError:
            raise
        except Exception as e:                  # noqa: BLE001
            raise ValueError(_mask_error(e, password)["error"]) from None

        def part(rect) -> list[float]:
            x0, y0, x1, y1 = page_to_view(rect, rotation, 1)
            return [x0 / w, y0 / h, x1 / w, y1 / h]

        return {"page": number, "pages": total, "ratio": h / w, "found_on": sorted(found["pages"]),
                "image": "data:image/png;base64," + base64.b64encode(image).decode("ascii"),
                "boxes": [{**b, "view": [part(r) for r in b["rects"]]} for b in found["pages"].get(number, [])]}

    def close(self) -> None:
        """프로그램을 끝낼 때: 돌고 있는 일을 바로 멈추고, 만들다 만 결과 파일을 지운다."""
        job = self.job
        if not job or job["done"]:
            return
        job["cancel"].set()
        if job["pool"]:
            from pdf_masker.workers import terminate

            terminate(job["pool"])
        for out in list(job["writing"].values()):
            _drop(out)

    def poll(self, job_id: str) -> dict:
        job = self.job
        if not job or job["id"] != job_id:
            return {"stale": True, "done": True, "items": []}
        done = job["done"]
        return {"done": done, "stopped": job["stopped"], "result": job["result"],
                "items": [{k: v for k, v in item.items()} for item in job["items"]]}

    def stop(self) -> None:
        if self.job:
            self.job["cancel"].set()

    def busy(self) -> bool:
        return bool(self.job and not self.job["done"])


RECEIVED = "서무비서 받은 파일"


def locate(index, folders: list[str], files: list[dict], wait: float = 5.0) -> list[str | None]:
    """창에 끌어다 놓은 파일의 위치를 찾는다.

    브라우저 창은 놓은 파일의 경로를 알려 주지 않는다. 그래서 파일 찾기 색인에서 이름·크기·고친 때가
    같은 파일을 찾는다. 색인을 만든 뒤에 생긴 파일은 아는 폴더들에서 바로 찾아본다. 하나로 정해지지 않으면 None
    (그때는 화면이 receive 로 내용을 보낸다).
    """
    if folders:
        index.ensure(folders)
        index.wait(wait)
    entries, dirs = index.entries, index.dirs
    by_name: dict[str, list[tuple]] = {}
    wanted = {str(f.get("name", "")) for f in files}
    for e in entries:
        if e[1] in wanted:
            by_name.setdefault(e[1], []).append(e)
    out: list[str | None] = []
    for f in files:
        size, mtime = int(f.get("size") or -1), float(f.get("mtime") or 0) / 1000     # 화면은 밀리초로 보낸다
        same = [e for e in by_name.get(str(f.get("name", "")), []) if e[3] == size]
        if mtime:                               # 이름·크기가 같은 다른 사본을 잘못 고르지 않게 고친 때까지 맞춘다
            same = [e for e in same if abs(e[4] - mtime) < 2.5]
        found = {os.path.join(dirs[e[2]], e[1]) for e in same}
        found = {p for p in found if os.path.isfile(p)}
        if not found and mtime:
            found = _fresh(str(f.get("name", "")), size, mtime, [*dirs, *_picture_folders()])
        out.append(found.pop() if len(found) == 1 else None)
    return out


def _picture_folders() -> list[str]:
    """사진이 흔히 있는 곳. 파일 찾기의 기본 폴더에는 들어 있지 않다."""
    roots = [Path.home(), *([Path(os.environ["OneDrive"])] if os.environ.get("OneDrive") else [])]
    return [str(r / n / s) if s else str(r / n) for r in roots for n in ("Pictures", "사진") for s in ("", "Screenshots", "스크린샷", "Camera Roll", "카메라 앨범") if (r / n / s).is_dir()]


def _fresh(name: str, size: int, mtime: float, folders: list[str]) -> set[str]:
    if not name or os.path.basename(name) != name or name in (".", ".."):
        return set()
    out, until = set(), time.monotonic() + 3        # 느린 공유 폴더에서 오래 붙들리지 않게
    for folder in dict.fromkeys(folders):
        if time.monotonic() > until:
            return set()                        # 다 보지 못했으면 다른 사본이 있는지 알 수 없다
        path = os.path.join(folder, name)
        try:
            st = os.stat(path)
        except OSError:
            continue
        if st.st_size == size and abs(st.st_mtime - mtime) < 2.5:
            out.add(path)
    return out


def receive(data: bytes, name: str, mtime: float = 0) -> str:
    """위치를 알 수 없는 놓은 파일을 '서무비서 받은 파일' 폴더에 사본으로 둔다. 똑같은 사본이 있으면 그것을 쓴다."""
    from .forms import _copy_new, default_folder, safe_name

    if not name.lower().endswith(tuple({e for exts in TOOLS.values() for e in exts})):
        raise ValueError("이 기능에서 다룰 수 없는 파일입니다.")
    folder, plain = Path(default_folder()).parent / RECEIVED, Path(safe_name(name))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            made, n = Path(tmp) / "file", 1
            made.write_bytes(data)
            while True:
                dest = folder / f"{plain.stem}{f' ({n})' if n > 1 else ''}{plain.suffix}"
                if dest.is_file() and dest.stat().st_size == len(data) and dest.read_bytes() == data:
                    return str(dest)
                if _copy_new(made, dest):
                    if mtime > 0:
                        os.utime(dest, (mtime, mtime))
                    return str(dest)
                n += 1
    except OSError as e:
        raise ValueError(f"파일을 받아 두지 못했습니다. ‘파일 고르기’로 넣어 주세요. ({e.strerror or e})") from None
