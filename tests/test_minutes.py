"""회의록을 한글(hwpx) 문서로."""
import io
import re
import xml.dom.minidom
import zipfile

from worknote import minutes

M = {"title": "주간 업무 <회의> & 점검", "date": "2026-12-24 14:00", "place": "본관 3층", "attendees": "김가람, 이나래", "agenda": "1. 예산\n2. 일정",
     "content": "첫 줄\n\n셋째\t줄\x07", "decisions": ""}
TASKS = [{"task": "자료 정리", "owner": "김가람", "due": "2026-12-31", "done": 0}, {"task": " ", "owner": "", "due": "", "done": 0}, {"task": "예약", "owner": "", "due": "", "done": 1}]


def read(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.testzip() is None and z.namelist()[0] == "mimetype" and z.infolist()[0].compress_type == zipfile.ZIP_STORED
    for n in z.namelist():
        if n.endswith((".xml", ".hpf")):
            xml.dom.minidom.parseString(z.read(n))
    return z, z.read("Contents/section0.xml").decode()


def rows(section):
    table = section[section.index('id="1001"'):]
    out = {}
    for row in re.findall(r"<hp:tr>.*?</hp:tr>", table, re.S):
        label, value = ([re.sub("<[^>]+>", "", p) for p in re.findall(r"<hp:p .*?</hp:p>", c, re.S)] for c in re.findall(r"<hp:tc .*?</hp:tc>", row, re.S))
        out[re.sub(r"\s", "", label[0])] = value
    return table, out


def test_fills_the_form():
    z, section = read(minutes.make(M, TASKS))
    table, got = rows(section)
    assert got == {"회의명": ["주간 업무 &lt;회의&gt; &amp; 점검"], "일시": ["2026. 12. 24.(목) 14:00"], "장소": ["본관 3층"], "참석자": ["김가람, 이나래"], "불참자": [""],
                   "안건": ["1. 예산", "2. 일정"], "협의내용": ["첫 줄", "", "셋째    줄"], "결정사항": [""], "후속조치": ["1. 자료 정리(담당: 김가람, 기한: 12. 31.(목))", "2. 예약(완료)"], "다음회의": [""]}
    assert 'rowCnt="10"' in table and re.findall(r'rowAddr="(\d+)"', table) == [str(n) for n in range(10) for _ in "ab"] and 'rowSpan="2"' not in table
    assert "주간 업무 &lt;회의&gt; &amp; 점검 회의록" in section and "20○○" not in section and "2026.     ." in section
    assert "<회의> & 점검" in z.read("Preview/PrvText.txt").decode() and "2026-12-05" not in z.read("Contents/content.hpf").decode()
    assert minutes.file_name(M) == "2026-12-24 주간 업무 <회의> & 점검 회의록.hwpx"


def test_empty_meeting_and_name():
    empty = dict.fromkeys(M, "")
    _, section = read(minutes.make(empty, []))
    assert set(map(tuple, rows(section)[1].values())) == {("",)} and "<hp:t>회의록</hp:t>" in section
    assert minutes.file_name(empty) == "회의록.hwpx" and minutes.file_name({**empty, "title": "간부 회의록"}) == "간부 회의록.hwpx"


def test_masking_reads_it(tmp_path):
    from pdf_masker.masker import MaskOptions, mask_file

    (tmp_path / "a.hwpx").write_bytes(minutes.make({**M, "content": "연락처 010-2222-3333"}, TASKS))
    r = mask_file(tmp_path / "a.hwpx", tmp_path / "b.hwpx", MaskOptions(ocr=False))
    assert r.counts["mobile"] == 1 and r.remaining == 0


def test_button(tmp_path):
    from worknote.server import Api
    from worknote.store import Store

    store, opened = Store(tmp_path / "n.db"), []
    try:
        api = Api(store)
        api.opener = opened.append
        store.set_setting("form_folder", str(tmp_path / "out"))
        m = store.add("meetings", **M)
        store.add("actions", meeting_id=m, task="할 일")
        for name in ("2026-12-24 주간 업무 _회의_ & 점검 회의록.hwpx", "2026-12-24 주간 업무 _회의_ & 점검 회의록 (2).hwpx"):
            r = api.do_meeting_hwpx({"id": m})
            assert r["opened"] and opened[-1] == r["path"] and r["path"].endswith(name)
    finally:
        store.close()
