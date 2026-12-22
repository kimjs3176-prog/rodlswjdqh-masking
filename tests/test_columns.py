"""표의 '성명' 열 아래로 이어진 이름 가리기. 이름은 모두 지어낸 것이다."""
import re
import zipfile

import pymupdf as fitz
import pytest
from openpyxl import Workbook, load_workbook

from pdf_masker.masker import MaskOptions, mask_file
from pdf_masker.patterns import column_kind

OPTS = MaskOptions(ocr=False)
NAMES = ["김가람", "이나래", "박 다 온", "남궁라온", "최마"]
ROWS = [["연번", "성명", "부서", "비고"]] + [[str(i + 1), n, "총무팀", "정상"] for i, n in enumerate(NAMES)]
KEEP = ["총무팀", "정상", "연번", "성명", "부서", "비고"]


def gone(text):
    return not any(n in text or n.replace(" ", "") in text for n in NAMES)


def test_excel(tmp_path):
    wb = Workbook()
    ws = wb.active
    for r in [*ROWS, [], ["구분", "내용"], ["이월", "정산"], ["정보화", "전산망"]]:
        ws.append(r)
    wb.save(tmp_path / "a.xlsx")
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS)
    out = [[c.value for c in row] for row in load_workbook(tmp_path / "o.xlsx").active.iter_rows()]
    assert gone(str(out)) and all(k in str(out) for k in [*KEEP, "이월", "정산", "정보화", "전산망"])
    assert r.counts == {"name": 5} and r.remaining == 0


def test_excel_partial_and_words_that_are_not_names(tmp_path):
    wb = Workbook()
    ws = wb.active
    for r in [["담당자", "금액"], ["김가람", 1], ["정보팀", 2], ["홍보실", 3], ["전산센터", 4], ["없음", 5], ["이나래", 6], ["사업명", 7], ["전구", 8], ["송장", 9], ["하준", 10]]:
        ws.append(r)
    wb.save(tmp_path / "a.xlsx")
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", MaskOptions(ocr=False, partial=True))
    out = [c.value for c in load_workbook(tmp_path / "o.xlsx").active["A"]]
    assert out == ["담당자", "김*람", "정보팀", "홍보실", "전산센터", "없음", "이*래", "사업명", "전구", "송장", "하*"] and r.remaining == 0


def test_hwpx_with_merged_cells(tmp_path):
    def cell(text, row, col):
        return (f'<hp:tc><hp:subList><hp:p id="0"><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>'
                f'<hp:cellAddr colAddr="{col}" rowAddr="{row}"/><hp:cellSpan colSpan="1" rowSpan="1"/></hp:tc>')
    # 첫 열은 세로로 합쳐져 있어 둘째 줄부터 칸이 하나 적다
    rows = "<hp:tr>" + cell("구분", 0, 0) + cell("성명", 0, 1) + cell("부서", 0, 2) + "</hp:tr>"
    for i, n in enumerate(NAMES, 1):
        rows += "<hp:tr>" + (cell("이용자", i, 0) if i == 1 else "") + cell(n, i, 1) + cell("정보화", i, 2) + "</hp:tr>"
    with zipfile.ZipFile(tmp_path / "a.hwpx", "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="x" xmlns:hp="y"><hp:p id="1"><hp:run><hp:tbl>{rows}</hp:tbl></hp:run></hp:p></hs:sec>')
    r = mask_file(tmp_path / "a.hwpx", tmp_path / "o.hwpx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.hwpx") as z:
        out = z.read("Contents/section0.xml").decode()
    assert gone(out) and out.count("정보화") == 5 and "이용자" in out and r.counts == {"name": 5} and r.remaining == 0


def test_word_with_wide_cells(tmp_path):
    def cell(text, span=1):
        wide = f'<w:tcPr><w:gridSpan w:val="{span}"/></w:tcPr>' if span > 1 else ""
        return f"<w:tc>{wide}<w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"
    rows = "<w:tr>" + cell("구분", 2) + cell("성명") + cell("부서") + "</w:tr>"
    for n in NAMES:
        rows += "<w:tr>" + cell("이월") + cell("정산") + cell(n) + cell("정보화") + "</w:tr>"
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body><w:tbl>{rows}</w:tbl><w:p><w:r><w:t>이월</w:t></w:r></w:p></w:body></w:document>')
    r = mask_file(tmp_path / "a.docx", tmp_path / "o.docx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.docx") as z:
        out = z.read("word/document.xml").decode()
    assert gone(out) and out.count("정보화") == 5 and out.count("이월") == 6 and r.counts == {"name": 5} and r.remaining == 0


@pytest.mark.parametrize("partial", [False, True])
def test_pdf(tmp_path, partial):
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate(ROWS):
        for x, text in enumerate(row):
            page.insert_text((60 + x * 110, 100 + y * 24), text, fontname="korea", fontsize=11)
    page.insert_text((170, 330), "정산", fontname="korea", fontsize=11)       # 표에서 떨어진 글
    doc.save(tmp_path / "a.pdf")
    r = mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", MaskOptions(ocr=False, partial=partial))
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert gone(text) and all(k in text for k in KEEP) and "정산" in text
    assert text.count("총무팀") == 5 and r.counts == {"name": 5} and r.remaining == 0


def sheet(tmp_path, rows, merge=()):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for m in merge:
        ws.merge_cells(m)
    wb.save(tmp_path / "a.xlsx")
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS)
    assert r.remaining == 0
    return [[c.value for c in row] for row in load_workbook(tmp_path / "o.xlsx").active.iter_rows()]


def test_form_labels_are_not_taken_for_names(tmp_path):
    """'성명' 아래에 다른 이름표가 이어지는 양식: 이름표는 그대로, 그 옆의 이름은 가린다."""
    rows = [["성명", "김가람"], ["신청인", "이나래"], ["양도인", "최마루"], ["현주소", "다온동"], ["연구비", "천원"], ["신청일", "1.2"]]
    assert sheet(tmp_path, rows) == [["성명", "***"], ["신청인", "***"], ["양도인", "***"], *rows[3:]]


def test_label_on_the_left_wins_over_the_column(tmp_path):
    assert sheet(tmp_path, [["신청인", "주소"], ["성명", "이나래"]])[1] == ["성명", "***"]


def test_names_ending_like_departments_and_dressed_names(tmp_path):
    names = ["김은실", "박진국", "태가람", "1. 김가람", "김가람(남)", "김가람, 이나래", "이나래 과장", None, "최마루"]
    out = [r[0] for r in sheet(tmp_path, [["성명", "부서"], *[[n, 1] if n else [None, None] for n in names]])]
    assert out == ["성명", "***", "***", "***", "1. ***", "***(남)", "***, ***", "*** 과장", None, "***"]


def test_other_heads_and_merged_head(tmp_path):
    for head in ("신청자", "참석자명", "강사명", "성명/직위", "직원명", "성명(한글)"):
        assert sheet(tmp_path, [[head], ["김가람"]])[1] == ["***"], head
    assert sheet(tmp_path, [["성명", None, "부서"], [1, "김가람", "총무팀"]], ["A1:B1"])[1] == [1, "***", "총무팀"]
    assert sheet(tmp_path, [["담당자"], ["신청일"], ["기준일"], ["공급자"], ["강서구"], ["전산"], ["김가람"]]) == [["담당자"], ["신청일"], ["기준일"], ["공급자"], ["강서구"], ["전산"], ["***"]]


def test_pdf_list_going_on_to_the_next_page_and_form(tmp_path):
    doc = fitz.open()
    for rows in ([["성명", "부서"], ["김가람", "총무팀"]], [["이나래", "총무팀"], ["최마루", "총무팀"]]):
        page = doc.new_page()
        for y, row in enumerate(rows):
            for x, text in enumerate(row):
                page.insert_text((60 + x * 110, 100 + y * 24), text, fontname="korea", fontsize=11)
    page = doc.new_page()
    for y, row in enumerate([["성명", "김가람"], ["현주소", "가온동"], ["하는 일", "나래원"]]):
        for x, text in enumerate(row):
            page.insert_text((60 + x * 110, 100 + y * 24), text, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    r = mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = "".join(p.get_text() for p in out)
    assert not any(n in text for n in ("김가람", "이나래", "최마루")) and all(k in text for k in ("가온동", "나래원", "총무팀"))
    assert r.counts == {"name": 4} and r.remaining == 0


@pytest.mark.parametrize("head", ["지급액", "지급일", "강의료", "주소지", "고향", "이수일", "연락처*", "서명*"])
def test_next_head_does_not_turn_the_column_off(tmp_path, head):
    assert [r[0] for r in sheet(tmp_path, [["성명", head], ["김가람", 1], ["이나래", 2]])] == ["성명", "***", "***"]
    pages = ["".join(f"<w:tr>{''.join(f'<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>' for t in row)}</w:tr>" for row in (["성명", head], ["김가람", "1"], ["이나래", "2"]))]
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl>' + pages[0] + "</w:tbl></w:body></w:document>")
    mask_file(tmp_path / "a.docx", tmp_path / "o.docx", OPTS)
    with zipfile.ZipFile(tmp_path / "o.docx") as z:
        text = z.read("word/document.xml").decode()
    assert "김가람" not in text and "이나래" not in text and (head in text or head == "이수일")      # '이수일'은 사람 이름이기도 하다
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate([["성명", head], ["김가람", "1"], ["이나래", "2"]]):
        for x, t in enumerate(row):
            page.insert_text((60 + x * 110, 100 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert "김가람" not in text and "이나래" not in text and (head in text or head == "이수일")


def test_names_that_look_like_words(tmp_path):
    names = "이해인 이해원 박성군 안성자 홍성군 이해금 조경원 안성일 김해원 이중원 조경자 신장일 장성국 안동국".split() + ["김 가람"]
    for head in ("신청인", "담당자", "대표자", "성명"):
        assert [n for n, r in zip(names, sheet(tmp_path, [[head], *[[n] for n in names]])[1:]) if re.sub(r"[* ]", "", r[0])] == [], head


def test_ordinary_words_are_left_alone(tmp_path):
    for rows in ([["교육명"], ["지게차"], ["서예반"], ["인문학"]], [["검사명"], ["심전도"]], [["제품 이름"], ["우산"], ["공책"], ["연필"]], [["파일 이름"], ["주소록"]],
                 [["담당자"], ["주 업무"]]):
        assert sheet(tmp_path, rows) == rows
    assert sheet(tmp_path, [["성명"], ["김가람"], [None], ["물품"], ["우산"], ["연필"]]) == [["성명"], ["***"], [None], ["물품"], ["우산"], ["연필"]]


def test_pdf_new_table_on_the_next_page(tmp_path):
    doc = fitz.open()
    for rows in ([["성명", "부서"], ["김가람", "총무팀"], ["이나래", "총무팀"]], [["안내 말씀", ""], ["물품", "수량"], ["우산", "1"], ["연필", "2"]]):
        page = doc.new_page()
        for y, row in enumerate(rows):
            for x, t in enumerate(row):
                page.insert_text((60 + x * 110, 100 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = "".join(p.get_text() for p in out)
    assert "김가람" not in text and "우산" in text and "연필" in text


HEADS = ["팀원 이름", "직위/이름", "아동 이름", "구성원 이름", "연구원 성함", "① 이름", "1. 이름", "No. 이름", "소속/이름", "어르신 성함", "교육생 이름", "참석명단", "신청 명단", "수강명단", "담당"]


@pytest.mark.parametrize("head", HEADS)
def test_any_persons_name_head(head):
    assert column_kind(head) in ("name", "person")


@pytest.mark.parametrize("head", ["제품 이름", "파일이름", "부서 이름", "행사 이름", "교육명", "검사명", "사업명", "이름 변경"])
def test_names_of_things(head):
    assert column_kind(head) is None


@pytest.mark.parametrize("above", [["Nguyen Van", "총무팀"], ["-", "총무팀"], ["기획팀", ""], ["선우 가온빛", "과장"], ["- 2 -", ""], ["참석자 현황", ""]])
def test_pdf_next_page_keeps_the_list_whatever_comes_first(tmp_path, above):
    doc = fitz.open()
    for rows in ([["성명", "부서"], *[["김가람", "총무팀"]] * 30], [above, ["이나래", "총무팀"], ["최마루", "총무팀"]]):
        page = doc.new_page()
        for y, row in enumerate(rows):
            for x, t in enumerate(row):
                if t:
                    page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    r = mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = "".join(p.get_text() for p in out)
    assert not any(n in text for n in ("김가람", "이나래", "최마루")) and r.remaining == 0


@pytest.mark.parametrize("odd", ["기획팀", "Nguyen Van", "-", "응웬반안짱"])
def test_excel_list_goes_on_after_a_blank_row(tmp_path, odd):
    out = [r[0] for r in sheet(tmp_path, [["성명", "부서"], ["김가람", "총무"], [None, None], [odd, "총무"], ["이나래", "총무"], ["박다온", "총무"]])]
    assert out == ["성명", "***", None, odd, "***", "***"]


def test_excel_birthdays_after_a_blank_row(tmp_path):
    out = str(sheet(tmp_path, [["성명", "생년월일"], ["김가람", "90.1.2"], [None, None], ["이나래", "미상"], ["박다온", "91.2.3"]]))
    assert "91.2.3" not in out and "미상" in out


def test_more_names_that_look_like_words(tmp_path):
    for head, names in (("성명", "문경자 배정자 이전자 강동구 백신자 구미자 장인자 전화자 오전자 우대표".split() + ["김 지원", "박 정원"]),
                        ("담당자", "배정원 조수일 배수인 배정자 정규일 하동원 이현 김철 최영 정우".split())):
        assert [n for n, r in zip(names, sheet(tmp_path, [[head], *[[n] for n in names]])[1:]) if re.sub(r"[* ]", "", r[0])] == [], head
    assert sheet(tmp_path, [["성명"], ["김가람 010-1234-5678"], ["이나래 과장 narae@example.com"]])[1][0].startswith("***")
    for word in "정보실 인사실 인사국 지원실 채용률 채용비 양곡과 유치부 고등부 구독료 임산부 신장률 경영 구현".split():
        assert sheet(tmp_path, [["담당자"], [word]])[1] == [word], word


def test_unsure_cells_in_a_name_column_are_told(tmp_path):
    from pdf_masker.masker import scan_file

    rows = [["성명", "부서"], ["김가람", "총무"], ["Nguyen Van", "총무"], ["-", ""], ["이나래", "총무"], ["김하늘별", "총무"], ["최마루", "총무"]]
    sheet(tmp_path, rows)
    r = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS)
    note = [n for n in r.notes if "알 수 없어" in n]
    assert len(note) == 1 and "2곳" in note[0] and "Ng" in note[0] and "Nguyen" not in note[0] and "김하늘별" not in note[0] and "A3" in note[0]
    assert not [n for n in mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", MaskOptions(ocr=False, kinds=["mobile"])).notes if "알 수 없어" in n]
    assert not [n for n in mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", MaskOptions(ocr=False, keywords=["Nguyen Van", "김하늘별"])).notes if "알 수 없어" in n]
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate([*rows, ["이상 끝", ""]]):
        for x, t in enumerate(row):
            if t:
                page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    assert [n for n in scan_file(tmp_path / "a.pdf", OPTS).notes if "2곳" in n and "1쪽" in n]
    trs = "".join(f"<w:tr>{''.join(f'<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>' for t in row)}</w:tr>" for row in rows)
    with zipfile.ZipFile(tmp_path / "a.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body><w:tbl>{trs}</w:tbl></w:body></w:document>')
    assert [n for n in scan_file(tmp_path / "a.docx", OPTS).notes if "2곳" in n]


@pytest.mark.parametrize("head,word", [("성명", "업체"), ("담당자", "기관"), ("성명", "물품")])
def test_list_with_head_like_values_goes_on_after_a_blank_row(tmp_path, head, word):
    rows = [["구분", head, "비고"], ["개인", "김가람", "정상"], [None] * 3, [word, "박다온", "정상"], [word, "최마루", "정상"], [None] * 3, [word, "Alex Kim", "정상"], [word, "이나래", "정상"]]
    assert [r[1] for r in sheet(tmp_path, rows)] == [head, "***", None, "***", "***", None, "Alex Kim", "***"]


def test_new_table_after_a_blank_row_is_left_alone(tmp_path):
    rows = [["번호", "성명"], [1, "김가람"], [None, None], ["단계", "상태"], ["접수", "지연"], ["심사", "주의"], ["발송", "안정"]]
    assert sheet(tmp_path, rows)[3:] == rows[3:]
    assert [r[1] for r in sheet(tmp_path, [["번호", "성명"], [1, "김가람"], [None, None], [2, "이일자"], [3, "박다온"]])] == ["성명", "***", None, "***", "***"]


def test_names_once_lost_to_words(tmp_path):
    for head, names in (("성명", "강철 조영 민영 구현 고철 조영자 김성률 이용국 전기관".split() + ["남궁 가람", "문 지원"]), ("담당자", "조영자 민영자 조영관 김성률 박병률 강철".split())):
        assert [n for n, r in zip(names, sheet(tmp_path, [[head], *[[n] for n in names]])[1:]) if re.sub(r"[* ]", "", r[0])] == [], head
    for text, left in (("김가람 ☎ 010-1234-5678", "김가람"), ("이나래010-1234-5678", "이나래"), ("총무팀 박다온 010-1234-5678", "박다온"), ("최마루 Tel 02-123-4567", "최마루"), ("이나래, 강철", "강철")):
        assert left not in sheet(tmp_path, [["성명"], [text]])[1][0], text


@pytest.mark.parametrize("head", ["계약 상대방 이름", "업체 대표 이름", "팀 대표 이름", "통역 이름"])
def test_person_heads_that_end_like_things(head):
    assert column_kind(head) == "name"


@pytest.mark.parametrize("head", ["센터 이름", "매장 이름", "가게 이름", "연구소 이름", "거래처 이름", "반려견 이름", "팀 이름", "방 이름"])
def test_place_heads(head):
    assert column_kind(head) is None


def test_unsure_note_is_short_and_hidden(tmp_path):
    from pdf_masker.patterns import looks_unsure

    for text in "공석 채용예정 (공석) 소계 총계 지도교수 지원동기 출장지 교통편 학번 총무팀 -".split() + ["이하 여백", "※ 개인정보는 가려 주세요", "위와 같이 제출합니다", "2026년 12월"]:
        assert not looks_unsure("name", text), text
    sheet(tmp_path, [["성명"], ["김가람, Alex Kim"], ["김하늘별"], ["정하늘1"]])
    note = mask_file(tmp_path / "a.xlsx", tmp_path / "o.xlsx", OPTS).notes[0]
    assert "3곳" in note and not any(t in note for t in ("Alex", "김하늘", "정하늘"))


def test_pdf_long_cell_does_not_end_the_list_and_tail_is_told(tmp_path):
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate([["성명", "", "부서"], ["김가람", "", "총무"], ["담당 예정자는 추후 통보", "", "총무"], ["이나래", "", "총무"], ["Bora Lee", "", "총무"]]):
        for x, t in enumerate(row):
            if t:
                page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    r = mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        assert "이나래" not in out[0].get_text()
    assert [n for n in r.notes if "1곳" in n and "Bo" in n]


def test_member_heads_and_rates_beside_the_name_head(tmp_path):
    for head in ("대의원 이름", "시의원 이름", "의원 이름"):
        assert column_kind(head) == "name"
    for rate in ("성공률", "진척률", "하락률"):
        assert [r[1] for r in sheet(tmp_path, [["연번", "성명", rate], [1, "공석", "-"], [2, "김가람", "90%"], [3, "이나래", "80%"]])] == ["성명", "공석", "***", "***"]


def test_tables_after_a_blank_row(tmp_path):
    for rows in ([["구분", "주제", "진행", "준비물"], ["가", "화합", "1", "2"]], [["구분", "권역", "인구"], ["가", "호남", "1"]], [["번호", "안건", "발의"], ["가", "고용", "1"]]):
        assert sheet(tmp_path, [["연번", "성명"], [1, "김가람"], [None], *rows])[3:] == [r + [None] * (max(map(len, rows)) - len(r)) for r in rows]
    for odd in (["구분", None, "금액"], [2, "쩐반득", "주소", "번호"], [2, "외국인명", "5"]):
        assert sheet(tmp_path, [["연번", "성명", "금액"], [1, "김가람", 5], [None], odd, [3, "박다온", 5]])[4][1] == "***"


def test_unsure_note_lists_likely_names():
    from pdf_masker.patterns import looks_unsure

    for text in "김제임스 김가람A Kim LEE ①소피아 王小明 바트바야르 다온 압둘라 수실라 보람 쩐반득".split() + ["Trần Thị Hoa", "Nguyễn Văn An", "田中 太郎", "존 스미스", "김 가 람 이"]:
        assert looks_unsure("name", text), text


def test_dressed_names(tmp_path):
    for text in ("- 김가람", "김가람 & 이나래", "이나래 (총무팀 과장, 3급)", "총무팀장 김가람", "총무팀 김가람 과장"):
        out = sheet(tmp_path, [["성명"], [text]])[1][0]
        assert "가람" not in out and "나래" not in out, text
    for text in ("민원실 안내문", "교육과 강의실", "인사과 심사표", "홍보부 현수막", "한국 대학 연합회"):
        assert sheet(tmp_path, [["성명"], [text]])[1][0] == text


def test_pdf_second_table_below_is_left_alone(tmp_path):
    doc = fitz.open()
    page = doc.new_page()
    rows = [["연번", "성명", "부서"], ["1", "김가람", "총무"], ["2", "이나래", "총무"], ["항목", "개선 방안", "시기"], ["가", "소득 기준에서 재산으로 확대", ""], ["나", "강화", "1"], ["다", "조정", "2"]]
    for y, row in enumerate(rows):
        for x, t in enumerate(row):
            if t:
                page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert "강화" in text and "조정" in text and "김가람" not in text and "이나래" not in text


@pytest.mark.parametrize("group", [["구분", "계약직", "인원"], ["구분", "기술직", ""], ["직종", "사무직", "등급"]])
def test_group_rows_do_not_end_the_list(tmp_path, group):
    rows = [["연번", "성명", "부서"], ["1", "김가람", "총무"], None, group, ["2", "이나래", "총무"], ["3", "박다온", "총무"]]
    assert [r[1] for r in sheet(tmp_path, [r or [None] * 3 for r in rows])] == ["성명", "***", None, group[1], "***", "***"]
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate(r for r in rows if r):
        for x, t in enumerate(row):
            if t:
                page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert group[1] in text and not any(n in text for n in ("김가람", "이나래", "박다온"))


def test_list_goes_on_after_blank_rows_and_a_wide_note(tmp_path):
    rows = [["연번", "성명"], ["1", "김가람"], [None, None], [None, None], [None, None], ["2", "이나래"], ["3", "박다온"]]
    assert [r[1] for r in sheet(tmp_path, rows)] == ["성명", "***", None, None, None, "***", "***"]
    rows[5:] = [["물품", "수량"], ["우산", "주황"], ["연필", "하양"]]
    assert sheet(tmp_path, rows)[5:] == rows[5:]
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate([["성명", "부서"], ["김가람", "총무"], ["아래는 2분기에 새로 참여한 사람들입니다", ""], ["이나래", "총무"], ["박다온", "총무"]]):
        for x, t in enumerate(row):
            if t:
                page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", OPTS)
    with fitz.open(tmp_path / "o.pdf") as out:
        text = out[0].get_text()
    assert "새로 참여한" in text and not any(n in text for n in ("김가람", "이나래", "박다온"))


@pytest.mark.parametrize("partial", [False, True])
def test_guess_masks_unsure_cells(tmp_path, partial):
    opts = MaskOptions(ocr=False, guess=True, partial=partial)
    rows = [["연번", "성명", "부서"], ["1", "김가람", "총무"], ["2", "Nguyen Van An", "총무"], ["3", "바트바야르", "총무"], ["4", "공석", "총무"], ["5", "이나래, 쩐반득", "총무"], ["6", "박다온", "총무"]]
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    wb.save(tmp_path / "a.xlsx")
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate(rows):
        for x, t in enumerate(row):
            page.insert_text((60 + x * 200, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    for ext in ("xlsx", "pdf"):
        r = mask_file(tmp_path / f"a.{ext}", tmp_path / f"o.{ext}", opts)
        assert r.remaining == 0 and not r.unsure and not any("알 수 없어" in n for n in r.notes)
        if ext == "pdf":
            with fitz.open(tmp_path / "o.pdf") as out:
                text = out[0].get_text()
        else:
            text = "\n".join(str(c.value) for row in load_workbook(tmp_path / "o.xlsx").active.iter_rows() for c in row)
        assert "공석" in text and text.count("총무") == 6
        assert not any(n in text for n in ("가람", "guyen", "바야르", "나래", "반득", "다온")), text
        assert not partial or "바" in text
        r = mask_file(tmp_path / f"a.{ext}", tmp_path / f"p.{ext}", MaskOptions(ocr=False, partial=partial))
        assert len(r.unsure) == 3 and any("알 수 없는 칸도 가리기" in n for n in r.notes)


def test_guess_does_not_count_row_labels_as_left(tmp_path):
    doc = fitz.open()
    page = doc.new_page()
    for y, row in enumerate([["성명", "부서"], ["최마루", "총무팀"], ["방법", "온라인"], ["동행자", "인다빈"]]):
        for x, t in enumerate(row):
            page.insert_text((60 + x * 110, 60 + y * 24), t, fontname="korea", fontsize=11)
    doc.save(tmp_path / "a.pdf")
    assert mask_file(tmp_path / "a.pdf", tmp_path / "o.pdf", MaskOptions(ocr=False, guess=True)).remaining == 0
