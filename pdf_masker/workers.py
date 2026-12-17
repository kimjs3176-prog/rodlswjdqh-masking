# SPDX-License-Identifier: AGPL-3.0-or-later
"""여러 파일을 여러 프로세스로 나눠 처리한다.

파이썬은 한 프로세스 안에서 한 번에 한 작업만 계산하므로, 검사·마스킹을 별도 프로세스로 돌려
CPU 여러 개를 쓰고 창(화면)이 멈추지 않게 한다. 프로세스를 띄울 수 없는 환경이면 None 을 돌려주고,
부르는 쪽은 기존의 한 스레드 처리로 돌아간다.

창(tkinter) 없이도 시험할 수 있도록, 창 프로그램이 쓰는 계산(결과 파일 이름 정하기, 창 크기,
돌아간 쪽의 좌표 바꾸기)도 여기에 둔다.
"""

from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Callable

_pool: ProcessPoolExecutor | None = None
_failed = False


def worker_count() -> int:
    """다른 일을 할 수 있도록 CPU 하나는 남기고, 메모리를 생각해 최대 4개."""
    return max(1, min(4, (os.cpu_count() or 2) - 1))


def get_pool() -> ProcessPoolExecutor | None:
    global _pool, _failed
    if _pool is None and not _failed:
        try:
            _pool = ProcessPoolExecutor(max_workers=worker_count(),
                                        mp_context=multiprocessing.get_context("spawn"))
        except Exception:
            _failed = True
    return _pool


def reset_pool() -> None:
    """프로세스가 비정상 종료되어 풀을 못 쓰게 되면 버리고, 다음부터 한 스레드로 처리한다."""
    global _pool, _failed
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)
    _pool, _failed = None, True


def shutdown() -> None:
    global _pool
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)
        _pool = None


def terminate() -> None:
    """돌고 있는 작업 프로세스까지 바로 멈춘다 (창을 닫을 때).

    shutdown(wait=False) 만으로는 이미 시작한 검사·마스킹이 끝날 때까지 프로세스가 남는다.
    """
    global _pool
    pool, _pool = _pool, None
    if pool is None:
        return
    procs = list((getattr(pool, "_processes", None) or {}).values())
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    try:
        pool.shutdown(wait=False, cancel_futures=True)
    except Exception:
        pass
    for p in procs:
        try:
            p.join(timeout=3)
        except Exception:
            pass


# ---------------------------------------------------------------- 마스킹 실행

def _key(path: Path) -> str:
    """같은 파일인지 비교할 때 쓰는 값. Windows·macOS 는 대소문자를 가리지 않으므로 소문자로 본다."""
    return os.path.normcase(os.path.abspath(str(path))).lower()


def plan_outputs(files, out_dir=None, name_fn: Callable | None = None) -> dict[Path, Path]:
    """파일마다 저장할 결과 파일 경로를 미리 정한다.

    저장 폴더를 하나로 정하면 다른 폴더의 같은 이름 파일이 같은 결과 파일로 겹쳐 서로 덮어쓴다.
    겹치면 '이름_마스킹(2)', '이름_마스킹(3)' 처럼 번호를 붙이고, 넣은 원본 파일과도 겹치지 않게 한다.
    """
    if name_fn is None:
        from .masker import default_output_path as name_fn
    files = [Path(f) for f in files]
    taken = {_key(f) for f in files}
    plan: dict[Path, Path] = {}
    for src in files:
        base = Path(name_fn(src, out_dir))
        dst, n = base, 2
        while _key(dst) in taken:
            dst = base.with_name(f"{base.stem}({n}){base.suffix}")
            n += 1
        taken.add(_key(dst))
        plan[src] = dst
    return plan


def mask_files(files, outputs: dict, opts, *, overrides: dict | None = None, passwords: dict | None = None,
               report: Callable, cancel=None, pool=None, mask_fn: Callable | None = None) -> int:
    """files 를 가려 outputs 에 정한 경로로 저장하고, 가린 건수 합계를 돌려준다.

    진행 상황은 report(종류, 원본, 값) 으로 알린다: "mask_start", "masked"(결과), "mask_error"(설명).
    파일마다 "masked"·"mask_error" 는 꼭 한 번만 알린다. 프로세스가 죽어 풀을 못 쓰게 되면
    아직 끝나지 않은 파일만 한 스레드로 다시 가린다 (이미 끝난 파일을 또 가려 대장에 두 번 적지 않게).
    cancel(threading.Event 등)이 켜지면 남은 파일은 시작하지 않는다.
    """
    if mask_fn is None:
        from .masker import mask_file as mask_fn
    overrides = overrides or {}
    passwords = passwords or {}
    stopped = (lambda: cancel is not None and cancel.is_set())
    total = 0
    retry = list(files)
    if pool is not None:
        retry = []
        futures = {}
        for src in files:
            try:
                future = pool.submit(mask_fn, src, outputs[src], opts, passwords.get(src), overrides.get(src))
            except Exception:                       # 풀이 이미 망가졌거나 닫힘
                retry.append(src)
                continue
            futures[future] = src
            report("mask_start", src, None)
        for future in as_completed(futures):
            src = futures[future]
            if stopped():
                break
            try:
                result = future.result()
            except BrokenProcessPool:
                retry.append(src)
                continue
            except Exception as exc:
                report("mask_error", src, str(exc) or type(exc).__name__)
                continue
            total += len(result.findings)
            report("masked", src, result)
        if retry:
            reset_pool()
            retry = [f for f in files if f in set(retry)]   # 원래 순서대로
    for src in retry:
        if stopped():
            break
        report("mask_start", src, None)
        try:
            result = mask_fn(src, outputs[src], opts, passwords.get(src), overrides.get(src))
        except Exception as exc:
            report("mask_error", src, str(exc) or type(exc).__name__)
            continue
        total += len(result.findings)
        report("masked", src, result)
    return total


def needs_password(path) -> bool:
    """암호를 넣어야 열리는 PDF 인지."""
    if Path(path).suffix.lower() != ".pdf":
        return False
    try:
        import pymupdf as fitz

        with fitz.open(path) as doc:
            return bool(doc.needs_pass)
    except Exception:
        return False


# ---------------------------------------------------------------- 화면 계산

def fit_window(want_w: int, want_h: int, min_w: int, min_h: int, screen_w: int, screen_h: int,
               margin: int = 80) -> tuple[int, int, int, int, bool]:
    """화면에 들어가는 창 크기 (폭, 높이, 최소 폭, 최소 높이, 화면이 작아 최대화할지).

    작업 표시줄·제목 줄 몫으로 margin 만큼 남긴다. 1366×768 노트북에서 '마스킹하기' 단추가
    화면 밖으로 나가지 않게 하려는 것.
    """
    avail_w = max(400, screen_w - margin)
    avail_h = max(300, screen_h - margin)
    w, h = min(want_w, avail_w), min(want_h, avail_h)
    return w, h, min(min_w, avail_w), min(min_h, avail_h), (w < want_w or h < want_h)


def transform_rect(rect, matrix) -> list[float]:
    """사각형 네 꼭짓점을 행렬 (a, b, c, d, e, f) 로 옮긴 뒤 감싸는 사각형."""
    a, b, c, d, e, f = (float(v) for v in matrix)
    x0, y0, x1, y1 = (float(v) for v in rect)
    pts = [(x * a + y * c + e, x * b + y * d + f) for x in (x0, x1) for y in (y0, y1)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def page_to_view(rect, rotation_matrix, zoom: float) -> list[float]:
    """PDF 쪽 좌표(돌리기 전)를 미리보기 그림 위 좌표로. 돌아간 쪽(/Rotate)도 맞게 그린다."""
    return [v * zoom for v in transform_rect(rect, rotation_matrix)]


def view_to_page(x0: float, y0: float, x1: float, y1: float, derotation_matrix, zoom: float) -> list[float]:
    """미리보기 그림 위에서 끈 사각형을 PDF 쪽 좌표(돌리기 전, 마스킹에 쓰는 좌표)로."""
    shown = [min(x0, x1) / zoom, min(y0, y1) / zoom, max(x0, x1) / zoom, max(y0, y1) / zoom]
    return transform_rect(shown, derotation_matrix)
