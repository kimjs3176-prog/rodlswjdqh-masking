# SPDX-License-Identifier: AGPL-3.0-or-later
"""한글(hwpx) 용량 줄이기."""

import io
import zipfile

import pytest
from PIL import Image, ImageDraw

from worknote.shrink import HWPUNIT, shrink_hwpx

NS = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core"'


def photo(w=3000, h=2000, fmt="PNG", alpha=False) -> bytes:
    """사진처럼 색이 고르게 바뀌고 잡티가 있는 그림 (PNG 로는 크고 JPEG 로는 작다)."""
    base = Image.linear_gradient("L").resize((w, h)).convert("RGB")
    noise = Image.effect_noise((w, h), 40).convert("RGB")
    img = Image.blend(base, noise, 0.3)
    if alpha:
        img = img.convert("RGBA")
        img.putalpha(Image.linear_gradient("L").resize((w, h)))
    buf = io.BytesIO()
    img.save(buf, fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    return buf.getvalue()


def screenshot(w=1600, h=1000) -> bytes:
    """글자·선이 있는 화면 캡처 (PNG 가 작다)."""
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for y in range(20, h, 40):
        d.text((20, y), "업무 보고 2026 Report line " * 4, fill="black")
        d.line((0, y + 30, w, y + 30), fill=(200, 200, 200))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def pic(ref, width_in, height_in, clip=None):
    clip_xml = ""
    if clip:
        (l, r, t, b), (dw, dh) = clip
        clip_xml = f'<hp:imgClip left="{l}" right="{r}" top="{t}" bottom="{b}"/><hp:imgDim dimwidth="{dw}" dimheight="{dh}"/>'
    return (f'<hp:pic id="1"><hp:orgSz width="1" height="1"/><hp:curSz width="{int(width_in * HWPUNIT)}" height="{int(height_in * HWPUNIT)}"/>'
            f'<hc:img binaryItemIDRef="{ref}" bright="0"/>{clip_xml}</hp:pic>')


def make(path, images: dict, section: str, header: str = "", extra: dict | None = None):
    items = "".join(f'<opf:item id="{i}" href="BinData/{n}" media-type="image/{n.split(".")[-1]}" isEmbeded="1"/>' for i, (n, _) in images.items())
    hpf = (f'<?xml version="1.0" encoding="UTF-8"?><opf:package xmlns:opf="http://www.idpf.org/2007/opf/"><opf:manifest>'
           f'<opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
           f'<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/>{items}</opf:manifest></opf:package>')
    manifest = ('<?xml version="1.0" encoding="UTF-8"?><odf:manifest xmlns:odf="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
                + "".join(f'<odf:file-entry odf:full-path="BinData/{n}" odf:media-type="image/png"/>' for n, _ in images.values())
                + "</odf:manifest>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/hwp+zip")
        z.writestr("version.xml", '<?xml version="1.0"?><hv:HCFVersion xmlns:hv="x"/>')
        z.writestr("Contents/header.xml", f'<?xml version="1.0"?><hh:head xmlns:hh="h" {NS}>{header}</hh:head>')
        z.writestr("Contents/section0.xml", f'<?xml version="1.0"?><hs:sec xmlns:hs="s" {NS}><hp:p><hp:run>{section}<hp:t>본문</hp:t></hp:run></hp:p></hs:sec>')
        z.writestr("Contents/content.hpf", hpf)
        z.writestr("META-INF/manifest.xml", manifest)
        z.writestr("Preview/PrvText.txt", "본문")
        for name, data in images.values():
            z.writestr(zipfile.ZipInfo(f"BinData/{name}"), data)          # 한글처럼 그림은 압축하지 않고 넣는다
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return path


def read(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read(name)


def size_of(path, name):
    return Image.open(io.BytesIO(read(path, name))).size


def test_photo_png_becomes_small_jpeg(tmp_path):
    src = make(tmp_path / "보고서.hwpx", {"image1": ("image1.png", photo())}, pic("image1", 3, 2))
    original = src.read_bytes()
    r = shrink_hwpx(src)
    assert r.output == tmp_path / "보고서_용량줄임.hwpx" and r.after < r.before / 4
    assert (r.images, r.recoded, r.resized, r.removed) == (1, 1, 1, 0)
    assert src.read_bytes() == original                         # 원본은 그대로
    with zipfile.ZipFile(r.output) as z:
        first = z.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        assert "BinData/image1.jpg" in z.namelist() and "BinData/image1.png" not in z.namelist()
        hpf = z.read("Contents/content.hpf").decode()
        assert 'href="BinData/image1.jpg"' in hpf and 'media-type="image/jpg"' in hpf and 'id="image1"' in hpf
        assert 'full-path="BinData/image1.jpg"' in z.read("META-INF/manifest.xml").decode()
        assert b'binaryItemIDRef="image1"' in z.read("Contents/section0.xml")     # 본문은 이름이 아니라 id 로 부른다
    assert size_of(r.output, "BinData/image1.jpg") == (600, 400)                  # 3인치 × 200 dpi


def test_screenshot_stays_png_and_sharp(tmp_path):
    src = make(tmp_path / "a.hwpx", {"image1": ("image1.png", screenshot())}, pic("image1", 6, 3.75))
    r = shrink_hwpx(src)
    if r.output:                                                # 줄었다면 PNG 그대로 (글자가 흐려지는 JPEG 로 바꾸지 않음)
        with zipfile.ZipFile(r.output) as z:
            assert "BinData/image1.png" in z.namelist() and "BinData/image1.jpg" not in z.namelist()


def test_transparent_png_keeps_alpha(tmp_path):
    src = make(tmp_path / "a.hwpx", {"image1": ("image1.png", photo(alpha=True))}, pic("image1", 2, 1.3))
    r = shrink_hwpx(src)
    img = Image.open(io.BytesIO(read(r.output, "BinData/image1.png")))
    assert img.mode == "RGBA" and img.getchannel("A").getextrema()[0] < 255


def test_jpeg_resized_by_display_size_and_crop(tmp_path):
    images = {"a": ("a.jpg", photo(fmt="JPEG")), "b": ("b.jpg", photo(fmt="JPEG"))}
    crop = ((0, 1500, 0, 1000), (3000, 2000))                   # 왼쪽 위 1/4 만 잘라서 보임
    src = make(tmp_path / "a.hwpx", images, pic("a", 2, 1.5) + pic("b", 2, 1.5, crop))
    r = shrink_hwpx(src)
    assert size_of(r.output, "BinData/a.jpg") == (400, 267)
    assert size_of(r.output, "BinData/b.jpg") == (800, 533)     # 잘라 낸 만큼 크게 남긴다


def test_same_picture_used_twice_keeps_largest(tmp_path):
    src = make(tmp_path / "a.hwpx", {"a": ("a.jpg", photo(fmt="JPEG"))}, pic("a", 1, 0.67) + pic("a", 5, 3.34))
    r = shrink_hwpx(src)
    assert size_of(r.output, "BinData/a.jpg")[0] == 1000


def test_unknown_size_only_capped(tmp_path):
    header = '<hh:borderFill><hc:fillBrush><hc:imgBrush><hc:img binaryItemIDRef="bg"/></hc:imgBrush></hc:fillBrush></hh:borderFill>'
    src = make(tmp_path / "a.hwpx", {"bg": ("bg.jpg", photo(4000, 2600, fmt="JPEG"))}, "", header=header)
    r = shrink_hwpx(src, max_px=3000)
    assert size_of(r.output, "BinData/bg.jpg") == (3000, 1950)  # 크기를 모르면 너무 큰 것만 줄인다


def test_unused_picture_removed_but_referenced_kept(tmp_path):
    header = '<hh:borderFill><hc:img binaryItemIDRef="bg"/></hh:borderFill>'
    images = {"used": ("used.jpg", photo(800, 600, fmt="JPEG")), "bg": ("bg.png", b"x" * 50000), "old": ("old.png", photo(800, 600))}
    src = make(tmp_path / "a.hwpx", images, pic("used", 4, 3), header=header)
    r = shrink_hwpx(src)
    assert r.removed == 1
    with zipfile.ZipFile(r.output) as z:
        names = z.namelist()
        assert "BinData/old.png" not in names and "BinData/bg.png" in names and "BinData/used.jpg" in names
        assert 'id="old"' not in z.read("Contents/content.hpf").decode()
        assert "old.png" not in z.read("META-INF/manifest.xml").decode()


def test_keep_unused_when_asked(tmp_path):
    src = make(tmp_path / "a.hwpx", {"old": ("old.png", photo())}, "")
    r = shrink_hwpx(src, drop_unused=False)
    assert r.removed == 0 and "BinData/old.jpg" in zipfile.ZipFile(r.output).namelist()


def test_nothing_to_gain_makes_no_file(tmp_path):
    src = make(tmp_path / "글만.hwpx", {}, "")
    r = shrink_hwpx(src)
    assert r.output is None and r.saved == 0 and not (tmp_path / "글만_용량줄임.hwpx").exists()
    assert any("그림이 없는" in n for n in r.notes)


def test_existing_output_name_gets_number(tmp_path):
    src = make(tmp_path / "a.hwpx", {"i": ("i.png", photo())}, pic("i", 3, 2))
    (tmp_path / "a_용량줄임.hwpx").write_bytes(b"old")
    r = shrink_hwpx(src)
    assert r.output.name == "a_용량줄임(2).hwpx" and (tmp_path / "a_용량줄임.hwpx").read_bytes() == b"old"


@pytest.mark.parametrize("extra, message", [
    ({"META-INF/signatures.xml": "<sig/>"}, "전자서명"),
])
def test_refuses_signed(tmp_path, extra, message):
    src = make(tmp_path / "a.hwpx", {"i": ("i.png", photo())}, pic("i", 3, 2), extra=extra)
    with pytest.raises(ValueError, match=message):
        shrink_hwpx(src)


def test_refuses_encrypted_and_non_hwpx(tmp_path):
    enc = tmp_path / "enc.hwpx"
    with zipfile.ZipFile(enc, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("META-INF/manifest.xml", '<manifest><file-entry><encryption-data/></file-entry></manifest>')
    with pytest.raises(ValueError, match="암호"):
        shrink_hwpx(enc)
    docx = tmp_path / "a.hwpx"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml", "<w/>")
    with pytest.raises(ValueError, match="hwpx"):
        shrink_hwpx(docx)
    (tmp_path / "b.hwpx").write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="hwpx"):
        shrink_hwpx(tmp_path / "b.hwpx")


def test_broken_picture_left_alone(tmp_path):
    src = make(tmp_path / "a.hwpx", {"bad": ("bad.png", b"\x89PNG broken" * 1000), "ok": ("ok.png", photo())},
               pic("bad", 3, 2) + pic("ok", 3, 2))
    r = shrink_hwpx(src)
    assert read(r.output, "BinData/bad.png") == b"\x89PNG broken" * 1000 and r.recoded == 1


def test_bmp_converted_and_renamed(tmp_path):
    buf = io.BytesIO()
    Image.open(io.BytesIO(photo(1200, 800))).save(buf, "BMP")
    src = make(tmp_path / "a.hwpx", {"b": ("b.bmp", buf.getvalue())}, pic("b", 6, 4))
    r = shrink_hwpx(src)
    names = zipfile.ZipFile(r.output).namelist()
    assert "BinData/b.bmp" not in names and ("BinData/b.jpg" in names or "BinData/b.png" in names)
