# SPDX-License-Identifier: AGPL-3.0-or-later
"""중복 파일 정리."""

import os
import sys
import time

import pytest

from worknote import duplicates
from worknote.duplicates import Finder, find


def put(path, data, age=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (1_700_000_000 - age, 1_700_000_000 - age))
    return str(path)


def finish(finder, job):
    for _ in range(400):
        r = finder.poll(job["job"])
        if r["done"]:
            return r
        time.sleep(0.02)
    raise AssertionError("끝나지 않음")


@pytest.fixture
def tree(tmp_path):
    big = os.urandom(200_000)
    return {
        "root": tmp_path / "r",
        "first": put(tmp_path / "r" / "보고서.hwpx", big, age=100),
        "copy": put(tmp_path / "r" / "보고서 - 복사본.hwpx", big, age=500),
        "down": put(tmp_path / "r" / "다운로드" / "다른 이름.hwpx", big, age=900),
        "tail": put(tmp_path / "r" / "끝만 다름.hwpx", big[:-1] + bytes([big[-1] ^ 1])),
        "small1": put(tmp_path / "r" / "a.txt", b"same"),
        "small2": put(tmp_path / "r" / "b.txt", b"same"),
        "other": put(tmp_path / "r" / "c.txt", b"diff"),
    }


def test_groups_by_content_and_suggests_what_to_keep(tree):
    groups = find([str(tree["root"])])
    assert [[f["path"] for f in g] for g in groups] == [[tree["first"], tree["down"], tree["copy"]], [tree["small1"], tree["small2"]]]


def test_names_that_look_like_copies():
    for name in ("보고서 - 복사본", "보고서 - 복사본 (2)", "보고서 (1)", "보고서(3)", "사본 - 보고서", "Report - Copy", "Copy of Report", "보고서_사본"):
        assert duplicates._COPY.search(name), name
    for name in ("보고서", "2026년 보고서(안)", "보고서 (2026)", "사본대조필 목록", "photocopy"):
        assert not duplicates._COPY.search(name), name


def test_filters(tree, tmp_path):
    root = str(tree["root"])
    assert len(find([root], exts=(".txt",))) == 1 and len(find([root], min_size=1000)) == 1
    put(tree["root"] / "x.dll", b"lib" * 10)
    put(tree["root"] / "y.dll", b"lib" * 10)
    put(tree["root"] / "e1.txt", b"")
    put(tree["root"] / "e2.txt", b"")
    assert len(find([root])) == 2                                   # 프로그램 파일과 빈 파일은 빼고
    assert len(find([root], skip=(str(tree["root"] / "다운로드"),))[0]) == 2
    assert len(find([root, str(tree["root"] / "다운로드")])[0]) == 3     # 겹치는 폴더를 골라도 한 파일은 한 번만


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에서는 링크에 권한이 필요하다")
def test_links_are_not_duplicates(tmp_path):
    a = put(tmp_path / "a.pdf", b"x" * 5000)
    os.link(a, tmp_path / "b.pdf")
    os.symlink(a, tmp_path / "c.pdf")
    assert find([str(tmp_path)]) == []


def test_clean_moves_only_what_was_chosen(tree):
    gone = []
    finder = Finder(trash=lambda p: (gone.append(p), os.remove(p)))
    r = finish(finder, finder.scan([str(tree["root"])]))
    assert r["result"]["total"] == 2 and r["result"]["extra"] == 3 and r["result"]["bytes"] == 400_004
    r = finish(finder, finder.clean([tree["copy"], tree["down"]]))
    assert r["result"]["moved"] == gone == [tree["down"], tree["copy"]] and r["result"]["bytes"] == 400_000
    assert os.path.exists(tree["first"]) and [len(g) for g in finder.groups] == [2]


def test_clean_refuses_unsafe_requests(tree):
    finder = Finder(trash=lambda p: pytest.fail("지우면 안 된다"))
    with pytest.raises(ValueError):
        finder.clean([tree["copy"]])                                # 찾기 전
    finish(finder, finder.scan([str(tree["root"])]))
    with pytest.raises(ValueError, match="한 개는 남겨"):
        finder.clean([tree["small1"], tree["small2"]])
    with pytest.raises(ValueError, match="목록에 없는"):
        finder.clean([tree["copy"], tree["other"]])


def test_changed_after_scan_is_left(tree):
    finder = Finder(trash=os.remove)
    finish(finder, finder.scan([str(tree["root"])]))
    put(tree["root"] / "a.txt", b"SAME")                            # 남길 파일이 그사이 바뀌었다
    r = finish(finder, finder.clean([tree["small2"]]))
    assert not r["result"]["moved"] and "바뀌었거나" in r["result"]["failed"][0]["why"] and os.path.exists(tree["small2"])


def test_stops_when_files_would_be_lost_for_good(tree):
    def lost(path):
        os.remove(path)
        raise duplicates.PermanentDelete("휴지통을 쓰지 않음")

    finder = Finder(trash=lost)
    finish(finder, finder.scan([str(tree["root"])]))
    r = finish(finder, finder.clean([tree["copy"], tree["down"], tree["small2"]]))
    assert len(r["result"]["moved"]) == 1 and r["stopped"] and os.path.exists(tree["small2"])


@pytest.mark.skipif(sys.platform == "win32", reason="윈도우에는 휴지통이 있다")
def test_no_recycle_bin_here(tmp_path):
    path = put(tmp_path / "a.txt", b"x")
    with pytest.raises(OSError):
        duplicates.recycle(path)
    assert os.path.exists(path)


@pytest.mark.skipif(sys.platform != "win32", reason="윈도우 휴지통")
def test_real_recycle_bin(tmp_path):
    path = put(tmp_path / "서무비서 시험 파일.txt", b"x" * 100)
    duplicates.recycle(path)
    assert not os.path.exists(path)
    with pytest.raises(OSError, match="휴지통이 없는"):
        duplicates.recycle(r"\\server\share\a.txt")
