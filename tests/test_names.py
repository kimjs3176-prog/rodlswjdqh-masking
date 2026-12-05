import zipfile

import openpyxl
import pytest

from pdf_masker.cli import main
from pdf_masker.excel import mask_xlsx
from pdf_masker.hwpx import mask_hwpx
from pdf_masker.masker import MaskOptions
from pdf_masker.patterns import find_pii, mask_text
from pdf_masker.settings import append_ledger, export_ledger, load_settings, read_ledger, save_settings


def kinds(text, **kw):
    return [(m.kind, m.text) for m in find_pii(text, **kw)]


@pytest.mark.parametrize(
    "text,name",
    [
        ("성명: 홍길동", "홍길동"),
        ("성 명 홍길동 (인)", "홍길동"),
        ("대표자 남궁민수", "남궁민수"),
        ("신청인: 김철수 귀하", "김철수"),
        ("연구책임자 이영희 교수", "이영희"),
        ("발명자 박민", "박민"),
    ],
)
def test_names_after_labels(text, name):
    assert kinds(text, kinds=["name"]) == [("name", name)]


@pytest.mark.parametrize("text", ["담당자 연락처 010-1234-5678", "작성자 확인", "성명 기재", "이름 및 주소", "홍길동님 안녕하세요"])
def test_not_names(text):
    assert kinds(text, kinds=["name"]) == []


def test_name_partial():
    for text, masked in [("성명 홍길동", "성명 홍*동"), ("성명 김철", "성명 김*"), ("대표자 남궁민수", "대표자 남**수")]:
        assert mask_text(text, find_pii(text, kinds=["name"]), partial=True) == masked


def test_name_in_next_cell():
    assert kinds("홍길동", kinds=["name"], prev="성명") == [("name", "홍길동")]
    assert kinds("홍길동", kinds=["name"], prev="소속") == []
    assert kinds("확인", kinds=["name"], prev="성명") == []


@pytest.mark.parametrize(
    "text,partial",
    [
        ("주소: 서울특별시 종로구 세종대로 209", "주소: 서울특별시 종로구 **** ***"),
        ("전북특별자치도 익산시 평동로 457, 3층", "전북특별자치도 익산시 *** **** **"),
        ("경기도 성남시 분당구 정자동 178-1", "경기도 성남시 분당구 *** ***-*"),
        ("부산광역시 해운대구 센텀중앙로 79 101동 1203호", "부산광역시 해운대구 ***** ** **** *****"),
        # 상세주소(건물명·동·호·층·괄호)까지 가린다
        ("서울특별시 송파구 올림픽로 300 롯데월드타워 101층", "서울특별시 송파구 **** *** ****** ****"),
        ("경기 수원시 영통구 광교로 156 (이의동)", "경기 수원시 영통구 *** *** (***)"),
        ("서울 성동구 왕십리로 222 한양대 공학관 B동 201호", "서울 성동구 **** *** *** *** ** ****"),
        ("서울특별시 강남구 역삼동 737 래미안아파트 101동 202호입니다", "서울특별시 강남구 *** *** ****** **** ****입니다"),
        # 도로명의 '○○로 ○길', '○번길 ○-○'
        ("서울특별시 강서구 마곡중앙8로 7길 22", "서울특별시 강서구 ****** ** **"),
        ("경기도 고양시 일산동구 중앙로 1275번길 38-10", "경기도 고양시 일산동구 *** ****** **-**"),
        ("경기도 양평군 양평읍 양근리 산 12-4", "경기도 양평군 *** *** * **-*"),
        ("서울특별시 강남구 테헤란로 152에 있는 본사", "서울특별시 강남구 **** ***에 있는 본사"),
        # '주소' 이름표 뒤에는 시·도가 없어도 찾는다
        ("주소 : 강남구 테헤란로 152", "주소 : 강남구 **** ***"),
        ("주 소: 테헤란로 152, 302호", "주 소: **** **** ****"),
        ("현주소: 성남시 분당구 판교역로 235 에이치스퀘어 N동 7층", "현주소: 성남시 분당구 **** *** ****** ** **"),
    ],
)
def test_addresses(text, partial):
    matches = find_pii(text, kinds=["address"])
    assert [m.kind for m in matches] == ["address"]
    assert mask_text(text, matches, partial=True) == partial


def test_address_in_next_cell():
    text = "강남구 테헤란로 152, 101동 202호"
    assert mask_text(text, find_pii(text, kinds=["address"], prev="주소"), partial=True) == "강남구 **** **** **** ****"
    assert kinds("테헤란로 152", kinds=["address"], prev="작성일") == []


@pytest.mark.parametrize("text", ["본 사업은 서울에서 열린다", "서울시 소재 기업", "경기도 내 지원기관",
                                  "회의는 3층 대회의실에서 합니다", "1번 출구로 나와 2층으로 오세요", "주소 변경은 3층 민원실"])
def test_not_addresses(text):
    assert kinds(text, kinds=["address"]) == []


def test_exceptions():
    text = "대표 063-919-1234 / 담당 010-1234-5678"
    assert kinds(text, exceptions=["063 919 1234"]) == [("mobile", "010-1234-5678")]
    assert kinds("전북특별자치도 익산시 평동로 457", exceptions=["전북특별자치도 익산시 평동로 457, 농진원"]) == []


def test_xlsx_name_in_next_cell(tmp_path):
    src = tmp_path / "명부.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["성명", "홍길동", "소속", "기술사업화실"])
    wb.active.append(["대표 전화", "063-919-1234"])
    wb.save(src)
    out = tmp_path / "out.xlsx"
    result = mask_xlsx(src, out, MaskOptions(exceptions=["063-919-1234"]))
    assert result.remaining == 0
    rows = [[c.value for c in r] for r in openpyxl.load_workbook(out).active.iter_rows()]
    assert rows == [["성명", "***", "소속", "기술사업화실"], ["대표 전화", "063-919-1234", None, None]]


def test_hwpx_name_in_next_cell(tmp_path):
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'

    def cell(text):
        return f"<hp:tc><hp:subList><hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList></hp:tc>"

    body = (f"<hs:sec {ns}><hp:p><hp:run><hp:tbl><hp:tr>{cell('성 명')}{cell('홍길동')}{cell('소속')}{cell('기획팀')}"
            "</hp:tr></hp:tbl></hp:run></hp:p></hs:sec>")
    src = tmp_path / "doc.hwpx"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("Contents/section0.xml", body)
    result = mask_hwpx(src, tmp_path / "out.hwpx")
    xml = zipfile.ZipFile(tmp_path / "out.hwpx").read("Contents/section0.xml").decode()
    assert result.counts == {"name": 1} and "홍길동" not in xml and "기획팀" in xml


def test_settings_and_ledger(tmp_path, book_result=None):
    assert load_settings() == {}
    save_settings({"keywords": "홍길동", "kinds": {"email": False}})
    assert load_settings()["keywords"] == "홍길동"

    src = tmp_path / "a.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "010-1234-5678"
    wb.save(src)
    result = mask_xlsx(src, tmp_path / "a_out.xlsx")
    append_ledger(result)
    rows = read_ledger()
    assert len(rows) == 1 and rows[0]["가린 건수"] == 1 and "휴대전화번호 1" in rows[0]["항목별 건수"]
    # 처리 대장에는 원문 개인정보가 남지 않는다
    assert "1234-5678" not in str(rows)
    assert export_ledger(tmp_path / "대장.xlsx") == 1
    sheet = openpyxl.load_workbook(tmp_path / "대장.xlsx").active
    assert sheet["A1"].value == "처리 일시" and sheet["F2"].value == 1


def test_cli_except_and_ledger(tmp_path, capsys):
    src = tmp_path / "b.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["063-919-1234", "010-1234-5678"])
    wb.save(src)
    assert main([str(src), "-o", str(tmp_path / "o"), "-x", "063-919-1234", "--ledger"]) == 0
    row = [c.value for c in openpyxl.load_workbook(tmp_path / "o" / "b_마스킹.xlsx").active[1]]
    assert row == ["063-919-1234", "***-****-****"]
    assert len(read_ledger()) == 1


@pytest.mark.parametrize(
    "text,kind,partial",
    [
        ("생년월일: 1990.01.01", "birth", "생년월일: 1990.**.**"),
        ("출생 1985-12-31", "birth", "출생 1985-**-**"),
        ("생일 900101", "birth", "생일 90****"),
        ("차량번호 12가3456", "car", "차량번호 12가****"),
        ("서울 123나 4567 차량", "car", "서울 123나 **** 차량"),
        ("접속 IP 192.168.10.25", "ip", "접속 IP 192.168.**.**"),
        ("사업자등록번호 220-81-62517", "biz", "사업자등록번호 220-81-*****"),
        ("법인등록번호: 110111-1234567", "corp", "법인등록번호: 110111-*******"),
    ],
)
def test_more_kinds(text, kind, partial):
    matches = find_pii(text, kinds=list(__import__("pdf_masker.patterns", fromlist=["KINDS"]).KINDS))
    assert [m.kind for m in matches] == [kind]
    assert mask_text(text, matches, partial=True) == partial


@pytest.mark.parametrize("text", ["작성일 2024-01-15", "회의실 12층 3456호", "버전 1.2.3.4", "IP 300.1.1.1", "123-45-67890"])
def test_more_kinds_negatives(text):
    from pdf_masker.patterns import KINDS

    assert kinds(text, kinds=list(KINDS)) == []


def test_business_numbers_off_by_default():
    # 회사 번호는 기본으로 가리지 않고, 법인등록번호를 주민등록번호로 오인하지도 않는다
    assert kinds("220-81-62517 / 법인등록번호 110111-1234567") == []


# ---- 생년월일: 여러 형식, 표의 옆 칸, '년·월·일' 은 남김 ----
@pytest.mark.parametrize(
    "text,partial",
    [
        ("생년월일 19900101", "생년월일 1990****"),
        ("생년월일(만 나이): 1990.01.01 (35세)", "생년월일(만 나이): 1990.**.** (35세)"),
        ("생 년 월 일: 1990.01.01", "생 년 월 일: 1990.**.**"),
        ("생년 월일 1990.01.01", "생년 월일 1990.**.**"),
        ("생일: 1월 1일", "생일: *월 *일"),
        ("생년월일/성별 1990.01.01/남", "생년월일/성별 1990.**.**/남"),
        ("생년월일 '90.01.01", "생년월일 '90.**.**"),
        ("1990.01.01 (생년월일)", "1990.**.** (생년월일)"),
        ("생년월일 1990년 01월 01일생", "생년월일 1990년 **월 **일생"),
    ],
)
def test_birth_more_formats(text, partial):
    matches = [m for m in find_pii(text) if m.kind == "birth"]
    assert len(matches) == 1, text
    assert mask_text(text, matches, partial=True) == partial


def test_birth_full_mask_keeps_units():
    text = "생년월일 1990년 1월 1일"
    assert mask_text(text, find_pii(text)) == "생년월일 ****년 *월 *일"


def test_birth_not_rrn_and_not_plain_dates():
    assert kinds("생년월일 900101-1234567") == [("rrn", "900101-1234567")]
    assert kinds("작성일 1990.01.01") == []
    assert kinds("생년월일 1990.13.45") == []


def test_birth_in_next_cell():
    assert kinds("1990.01.01", prev="생년월일") == [("birth", "1990.01.01")]
    assert kinds("1990.01.01", prev="생년월일(만 나이)") == [("birth", "1990.01.01")]
    assert kinds("1990.01.01", prev="작성일") == []


def test_birth_table_cells_in_files(tmp_path):
    import pymupdf as fitz

    from pdf_masker.masker import mask_file

    # 엑셀 표
    src = tmp_path / "명부.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["성명", "홍길동", "생년월일", "1990.01.01"])
    wb.save(src)
    mask_file(src, tmp_path / "out.xlsx", MaskOptions(partial=True))
    row = [c.value for c in openpyxl.load_workbook(tmp_path / "out.xlsx").active[1]]
    assert row == ["성명", "홍*동", "생년월일", "1990.**.**"]

    # PDF 표 (이름표 칸과 값 칸이 떨어진 글 덩어리)
    pdf = tmp_path / "표.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "생년월일", fontname="korea")
    page.insert_text((220, 100), "1990년 1월 1일", fontname="korea")
    page.insert_text((72, 140), "작성일", fontname="korea")
    page.insert_text((220, 140), "2024.01.15", fontname="korea")
    doc.save(pdf)
    out = tmp_path / "표_out.pdf"
    result = mask_file(pdf, out, MaskOptions(partial=True))
    text = fitz.open(out)[0].get_text()
    assert result.counts == {"birth": 1}
    assert "1990" in text and "년" in text and "월" in text and "일" in text   # 년·월·일 은 남김
    assert "2024.01.15" in text                                                 # 다른 날짜는 그대로
