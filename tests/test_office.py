import zipfile

import pytest

docx = pytest.importorskip("docx")
pptx = pytest.importorskip("pptx")

from pdf_masker.masker import MaskOptions, mask_file, scan_file  # noqa: E402

RRN, TEL = "900101-1234567", "010-1234-5678"


@pytest.fixture
def word(tmp_path):
    path = tmp_path / "신청서.docx"
    d = docx.Document()
    d.add_paragraph("신청서")
    p = d.add_paragraph("주민등록번호: 9001")
    p.add_run("01-1234567").bold = True                     # 서식이 나뉜 번호
    d.add_paragraph("연락처\t" + TEL)                        # 탭으로 띄운 값
    table = d.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "성명", "홍길동"   # 표의 옆 칸
    section = d.sections[0]
    section.header.paragraphs[0].text = "담당 hong@example.com"
    section.footer.paragraphs[0].text = "대표 063-919-1234"
    # 링크 (mailto)
    rid = d.part.relate_to("mailto:kim@example.com", docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    d.add_paragraph(f"링크 {rid}")
    d.core_properties.author = "홍길동"
    d.save(path)
    # 변경 추적으로 지운 글 (w:delText) 을 직접 넣는다
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i)) for i in z.infolist()]
    out = tmp_path / "tmp.docx"
    with zipfile.ZipFile(out, "w") as z:
        for info, data in items:
            if info.filename == "word/document.xml":
                data = data.replace(
                    b"<w:body>",
                    b'<w:body><w:p><w:del w:id="1" w:author="a"><w:r><w:delText>'
                    + "옛 번호 010-9999-8888".encode() + b"</w:delText></w:r></w:del></w:p>", 1)
            z.writestr(info, data)
    out.replace(path)
    return path


def all_xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith((".xml", ".rels")))


def test_word(word, tmp_path):
    scan = scan_file(word, MaskOptions(exceptions=["063-919-1234"]))
    assert {f.where for f in scan.findings} >= {"본문", "머리글", "링크 주소"}
    out = tmp_path / "out.docx"
    result = mask_file(word, out, MaskOptions(exceptions=["063-919-1234"]))
    assert result.remaining == 0
    xml = all_xml(out)
    for secret in ("1234567", TEL, "홍길동", "hong@", "kim@", "010-9999-8888"):
        assert secret not in xml, secret
    assert "063-919-1234" in xml          # 예외는 그대로
    d = docx.Document(out)                # 워드가 여는 형식 그대로인지
    assert d.tables[0].cell(0, 0).text == "성명" and d.tables[0].cell(0, 1).text == "***"
    assert any(p.text == "주민등록번호: ******-*******" for p in d.paragraphs)


def test_word_partial(word, tmp_path):
    out = tmp_path / "out.docx"
    mask_file(word, out, MaskOptions(partial=True))
    texts = [p.text for p in docx.Document(out).paragraphs]
    assert "주민등록번호: 900101-*******" in texts and "연락처\t010-****-5678" in texts


def test_powerpoint(tmp_path):
    path = tmp_path / "발표.pptx"
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.shapes.title.text = f"담당자 홍길동 {TEL}"
    box = slide.shapes.add_textbox(0, 0, 100, 100)
    box.text_frame.text = f"주민번호 {RRN}"
    slide.notes_slide.notes_text_frame.text = "발표자 메모: hong@example.com"
    prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(path)

    out = tmp_path / "out.pptx"
    result = mask_file(path, out)
    assert result.pages == 2 and result.unit == "장" and result.remaining == 0
    assert {f.where for f in result.findings} == {"슬라이드 1", "노트 1"}
    xml = all_xml(out)
    for secret in ("홍길동", TEL, RRN, "hong@"):
        assert secret not in xml, secret
    shapes = pptx.Presentation(out).slides[0].shapes
    assert shapes.title.text == "담당자 *** ***-****-****"


def test_old_formats_explain(tmp_path):
    with pytest.raises(ValueError, match="docx 로 다시 저장"):
        mask_file(tmp_path / "a.doc", tmp_path / "b.doc")
    bad = tmp_path / "locked.docx"
    bad.write_bytes(b"\xd0\xcf\x11\xe0 encrypted")
    with pytest.raises(ValueError, match="암호"):
        scan_file(bad)
