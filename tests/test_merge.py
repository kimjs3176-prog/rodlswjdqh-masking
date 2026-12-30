# SPDX-License-Identifier: AGPL-3.0-or-later
"""여러 부 만들기: 조각난 칸도 찾아 채우고, 양식과 있던 파일은 건드리지 않는다."""

import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from worknote import forms, merge
from worknote.server import Api, ApiError
from worknote.store import Store

BODY = ('<hs:sec xmlns:hs="s" xmlns:hp="p"><hp:p id="1"><hp:run><hp:t>성명: {{이</hp:t></hp:run><hp:run><hp:t>름}} 님 {{ 소속 }}</hp:t></hp:run>'
        '<hp:linesegarray><hp:lineseg textpos="0"/></hp:linesegarray></hp:p>'
        '<hp:p id="2"><hp:run><hp:tbl><hp:tc><hp:p id="3"><hp:run><hp:t>{{금액:쉼표}}</hp:t></hp:run></hp:p></hp:tc></hp:tbl><hp:t>{{이름}}</hp:t></hp:run></hp:p>'
        '<hp:p id="4"><hp:run><hp:t>{{</hp:t></hp:run></hp:p><hp:p id="5"><hp:run><hp:t>끊김}}</hp:t></hp:run></hp:p></hs:sec>')


def template(folder: Path, body: str = BODY) -> Path:
    path = folder / "위촉장.hwpx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/hwp+zip")
        z.writestr("Contents/section0.xml", body)
        z.writestr("Preview/PrvText.txt", "{{이름}} 님")
        z.writestr("BinData/image1.png", b"picture")
    return path


def words(path) -> list[str]:
    root = ElementTree.fromstring(zipfile.ZipFile(path).read("Contents/section0.xml"))
    return ["".join(t.itertext()) for t in root.iter("{p}t")]


def test_fills_split_fields(tmp_path):
    path = template(tmp_path)
    before = path.read_bytes()
    assert merge.fields(path) == ["이름", "소속", "금액:쉼표"]        # 문단을 넘는 것은 칸이 아니다
    values = {"이름": "가 & <나>", "소속": "첫 줄\n둘째 줄", "금액:쉼표": "1,200"}
    r = merge.make(path, [{"name": "1 가", "values": values}, {"name": "../1:나", "values": {"이름": "다"}}, {"name": "1 가", "values": values}])
    folder = Path(r["folder"])
    assert r["count"] == 3 and folder.parent == tmp_path and len(list(folder.iterdir())) == 3 and (folder / "1 가 (2).hwpx").is_file()
    assert words(folder / "1 가.hwpx") == ["성명: 가 & <나>", " 님 첫 줄둘째 줄", "1,200", "가 & <나>", "{{", "끊김}}"]
    with zipfile.ZipFile(folder / "1 가.hwpx") as z:
        xml = z.read("Contents/section0.xml").decode()
        assert "첫 줄<hp:lineBreak/>둘째 줄" in xml and "lineseg" not in xml
        assert z.infolist()[0].filename == "mimetype" and z.infolist()[0].compress_type == zipfile.ZIP_STORED and z.read("BinData/image1.png") == b"picture"
        assert z.read("Preview/PrvText.txt").decode() == "가 & <나> 님"
    other = next(p for p in folder.iterdir() if not p.name.startswith("1 가"))
    assert "{{ 소속 }}" in "".join(words(other))                  # 명단에 없는 칸은 그대로
    assert path.read_bytes() == before
    assert merge.make(path, [{"name": "x", "values": {}}])["folder"].endswith("(2)")


def test_real_form(tmp_path):
    """함께 넣은 진짜 서식에 칸을 적어도 온전한 파일이 나온다."""
    source, path = forms.FILES / "공문(기안문).hwpx", tmp_path / "공문.hwpx"
    with zipfile.ZipFile(source) as a, zipfile.ZipFile(path, "w") as b:
        for i in a.infolist():
            data = a.read(i)
            b.writestr(i, data.replace("협조 요청".encode(), "{{제목}}".encode()) if i.filename == "Contents/section0.xml" else data)
    assert "제목" in merge.fields(path)
    out = next(Path(merge.make(path, [{"name": "가", "values": {"제목": "시험 제목"}}])["folder"]).iterdir())
    with zipfile.ZipFile(out) as a, zipfile.ZipFile(path) as b:
        assert a.testzip() is None and a.namelist() == b.namelist()
        assert "시험 제목" in a.read("Contents/section0.xml").decode() and a.read("Contents/header.xml") == b.read("Contents/header.xml")


def test_refuses(tmp_path):
    path = template(tmp_path, '<hp:p xmlns:hp="p"><hp:run><hp:t>칸 없음</hp:t></hp:run></hp:p>')
    with pytest.raises(ValueError, match="칸이 없습니다"):
        merge.make(path, [{"name": "가", "values": {}}])
    for n in (0, merge.MAX_COPIES + 1):
        with pytest.raises(ValueError, match="1부부터"):
            merge.make(path, [{"name": "가", "values": {}}] * n)
    with pytest.raises(ValueError, match="hwpx"):
        merge.fields(tmp_path / "옛.hwp")
    bad = tmp_path / "깨짐.hwpx"
    bad.write_bytes(io.BytesIO(b"no").getvalue())
    api = Api(Store(tmp_path / "t.db"))
    for body in ({"path": str(bad)}, {"path": str(tmp_path / "없음.hwpx")}):
        with pytest.raises(ApiError):
            api.do_merge_fields(body)
    for copies in (None, [1], [{"name": "가"}], [{"name": "가", "values": {"이름": 1}}]):
        with pytest.raises(ApiError, match="명단"):
            api.do_merge_make({"path": str(path), "copies": copies})
    assert not list(tmp_path.glob("* 만든 문서"))
