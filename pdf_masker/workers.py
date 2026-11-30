# SPDX-License-Identifier: AGPL-3.0-or-later
"""여러 파일을 여러 프로세스로 나눠 처리한다.

파이썬은 한 프로세스 안에서 한 번에 한 작업만 계산하므로, 검사·마스킹을 별도 프로세스로 돌려
CPU 여러 개를 쓰고 창(화면)이 멈추지 않게 한다. 프로세스를 띄울 수 없는 환경이면 None 을 돌려주고,
부르는 쪽은 기존의 한 스레드 처리로 돌아간다.
"""

from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor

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
