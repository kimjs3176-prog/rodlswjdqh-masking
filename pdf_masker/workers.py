# SPDX-License-Identifier: AGPL-3.0-or-later
"""여러 프로세스로 나눠 처리하기와, 쪽 미리보기에 쓰는 좌표 계산.

파이썬은 한 프로세스 안에서 한 번에 한 작업만 계산하므로, 파일이 여럿이면 검사·마스킹을 별도 프로세스로 돌려
CPU 여러 개를 쓰고 화면이 멈추지 않게 한다. 프로세스를 띄울 수 없는 환경이면 new_pool 이 None 을 돌려주고,
부르는 쪽은 한 스레드로 처리한다.
"""

from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor


def worker_count() -> int:
    """다른 일을 할 수 있도록 CPU 하나는 남기고, 메모리를 생각해 최대 4개."""
    return max(1, min(4, (os.cpu_count() or 2) - 1))


def new_pool(size: int) -> ProcessPoolExecutor | None:
    try:
        return ProcessPoolExecutor(max_workers=size, mp_context=multiprocessing.get_context("spawn"))
    except Exception:                           # noqa: BLE001 — 프로세스를 막아 둔 PC 에서도 한 스레드로 처리한다
        return None


def terminate(pool: ProcessPoolExecutor) -> None:
    """돌고 있는 작업 프로세스까지 바로 멈춘다 (프로그램을 끝낼 때).

    shutdown(wait=False) 만으로는 이미 시작한 검사·마스킹이 끝날 때까지 프로세스가 남는다.
    """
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


# ---------------------------------------------------------------- 쪽 미리보기 좌표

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
