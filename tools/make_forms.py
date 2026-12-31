# SPDX-License-Identifier: AGPL-3.0-or-later
"""서식 보관함에 넣을 한글(hwpx) 서식을 만든다: 법령 별지 서식(항목·칸을 원문대로)과 직접 짠 업무 서식.

    python tools/make_forms.py            서식 내용은 tools/form_defs.py 에 있다. worknote/form_files 에 hwpx 를 쓰고 forms.json 을 고친다.

미리보기 그림(previews/*.png)은 만든 hwpx 를 그림으로 바꿔 따로 넣는다. 다시 돌려도 같은 파일이 나온다.
"""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
FILES = ROOT / "worknote" / "form_files"
sys.path.insert(0, str(Path(__file__).resolve().parent))

NS = ('xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hp10="http://www.hancom.co.kr/hwpml/2016/paragraph" '
      'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
      'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf/" '
      'xmlns:hhs="http://www.hancom.co.kr/hwpml/2011/history" xmlns:hm="http://www.hancom.co.kr/hwpml/2011/master-page" xmlns:ooxmlchart="http://www.hancom.co.kr/hwpml/2016/ooxmlchart" xmlns:epub="http://www.idpf.org/2007/ops" '
      'xmlns:hwpunitchar="http://www.hancom.co.kr/hwpml/2016/HwpUnitChar" xmlns:config="urn:oasis:names:tc:opendocument:xmlns:config:1.0"')
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>'
LANGS = ("HANGUL", "LATIN", "HANJA", "JAPANESE", "OTHER", "SYMBOL", "USER")
FONTS = ("함초롬바탕", "함초롬돋움")
MM = 283.465                                      # 1mm = 283.465 HWPUNIT
NAVY, HEAD, GRAY = "#1F3864", "#E9EFF7", "#D9D9D9"


# ---------------------------------------------------------------- 내용을 적는 말 (form_defs.py 가 쓴다)

def P(text="", size=11, align="L", bold=False, font=0, before=0, after=0, indent=0, line=160, color="#000000", brk=False):
    """문단. size 는 pt, before·after 는 pt, indent 는 내어쓰기(pt), brk 는 새 쪽에서 시작."""
    return {"t": "p", "text": text, "size": size, "align": align, "bold": bold, "font": font, "before": before, "after": after, "indent": indent, "line": line, "color": color, "brk": brk}


def C(text="", cs=1, rs=1, align="L", size=10, bold=False, bg="", va="C", font=1, b="TBLR"):
    """표의 칸. cs·rs 는 합친 칸 수, bg 는 바탕색, b 는 그릴 테두리(=TB 는 위아래 남색 굵은 줄)."""
    return {"text": text, "cs": cs, "rs": rs, "align": align, "size": size, "bold": bold, "bg": bg, "va": va, "font": font, "b": b}


def H(text="", cs=1, rs=1, size=10, bg=HEAD, align="C"):
    return C(text, cs, rs, align, size, True, bg)


def M(text="", cs=1, rs=1, size=10):
    return C(text, cs, rs, "C", size)


def T(widths, rows, thick=True, after=6):
    """표. widths 는 비율, rows 는 (높이 mm, [칸…]). 글자만 적은 칸은 C(글자)."""
    return {"t": "t", "widths": widths, "rows": [(h, [C(c) if isinstance(c, str) else c for c in cells]) for h, cells in rows], "thick": thick, "after": after}


# ---------------------------------------------------------------- 한글 파일 짜기

class Doc:
    def __init__(self, landscape=False):
        self.w, self.h = (84188, 59528) if landscape else (59528, 84188)
        self.margin = 5669
        self.body = self.w - 2 * self.margin
        self.chars: dict = {}
        self.paras: dict = {}
        self.fills: dict = {}
        self.ids = 0
        self.char(10, False, 1, "#000000")
        self.para("L", 0, 0, 0, 160)
        self.fill("", "", False)
        self.text: list[str] = []

    def char(self, size, bold, font, color):
        return self.chars.setdefault((size, bold, font, color), len(self.chars))

    def para(self, align, before, after, indent, line):
        return self.paras.setdefault((align, before, after, indent, line), len(self.paras))

    def fill(self, borders, bg, thick_edges):
        return self.fills.setdefault((borders, bg, thick_edges), len(self.fills) + 1)

    def p(self, d, inner="", first=False):
        lines = d["text"].split("\n")
        char = self.char(d["size"], d["bold"], d["font"], d["color"])
        out = []
        for i, line in enumerate(lines):
            para = self.para(d["align"], 0 if i else d["before"], d["after"] if i == len(lines) - 1 else 0, d["indent"], d["line"])   # 위아래 간격은 첫 줄과 끝 줄에만
            self.text.append(line)
            t = f"<hp:t>{escape(line)}</hp:t>" if line else ""
            out.append(f'<hp:p id="0" paraPrIDRef="{para}" styleIDRef="0" pageBreak="{int(d.get("brk", False) and not i)}" columnBreak="0" merged="0">'
                       f'{inner if not i else ""}<hp:run charPrIDRef="{char}">{t}</hp:run></hp:p>')
        return "".join(out)

    def table(self, d, inner=""):
        total = sum(d["widths"])
        widths = [round(self.body * w / total) for w in d["widths"]]
        widths[-1] += self.body - sum(widths)
        heights = [round(h * MM) for h, _ in d["rows"]]
        nr, nc = len(heights), len(widths)
        taken = [[False] * nc for _ in range(nr)]
        body = []
        for r, (_, cells) in enumerate(d["rows"]):
            tcs, c = [], 0
            for cell in cells:
                while c < nc and taken[r][c]:
                    c += 1
                cs, rs = cell["cs"], cell["rs"]
                assert c + cs <= nc and r + rs <= nr, f"표 밖으로 나간 칸: {r}행 {cell['text']!r}"
                for y in range(r, r + rs):
                    for x in range(c, c + cs):
                        assert not taken[y][x], f"겹친 칸: {r}행 {cell['text']!r}"
                        taken[y][x] = True
                thick = "".join(e for e, on in (("T", r == 0), ("B", r + rs == nr)) if on) if d["thick"] else ""
                fill = self.fill(cell["b"], cell["bg"], thick)
                paras = self.p({"text": cell["text"], "size": cell["size"], "align": cell["align"], "bold": cell["bold"], "font": cell["font"], "before": 0, "after": 0, "indent": 0, "line": 130, "color": "#000000"})
                tcs.append(f'<hp:tc name="" header="0" hasMargin="1" protect="0" editable="0" dirty="0" borderFillIDRef="{fill}">'
                           f'<hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="{ {"C": "CENTER", "T": "TOP", "B": "BOTTOM"}[cell["va"]] }" linkListIDRef="0" linkListNextIDRef="0" textWidth="0" textHeight="0" hasTextRef="0" hasNumRef="0">{paras}</hp:subList>'
                           f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/><hp:cellSpan colSpan="{cs}" rowSpan="{rs}"/><hp:cellSz width="{sum(widths[c:c + cs])}" height="{sum(heights[r:r + rs])}"/>'
                           '<hp:cellMargin left="340" right="340" top="141" bottom="141"/></hp:tc>')
                c += cs
            body.append(f"<hp:tr>{''.join(tcs)}</hp:tr>")
        assert all(all(row) for row in taken), f"빈 칸이 남은 표: {[c['text'] for c in d['rows'][0][1]]}"
        self.ids += 1
        tbl = (f'<hp:tbl id="{1900000000 + self.ids}" zOrder="{self.ids}" numberingType="TABLE" textWrap="TOP_AND_BOTTOM" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" pageBreak="CELL" repeatHeader="0" '
               f'rowCnt="{nr}" colCnt="{nc}" cellSpacing="0" borderFillIDRef="1" noAdjust="0"><hp:sz width="{self.body}" widthRelTo="ABSOLUTE" height="{sum(heights)}" heightRelTo="ABSOLUTE" protect="0"/>'
               '<hp:pos treatAsChar="1" affectLSpacing="0" flowWithText="1" allowOverlap="0" holdAnchorAndSO="0" vertRelTo="PARA" horzRelTo="PARA" vertAlign="TOP" horzAlign="LEFT" vertOffset="0" horzOffset="0"/>'
               f'<hp:outMargin left="0" right="0" top="0" bottom="0"/><hp:inMargin left="340" right="340" top="141" bottom="141"/>{"".join(body)}</hp:tbl>')
        para = self.para("L", 0, d["after"], 0, 100)
        return (f'<hp:p id="0" paraPrIDRef="{para}" styleIDRef="0" pageBreak="0" columnBreak="0" merged="0">{inner}'
                f'<hp:run charPrIDRef="0">{tbl}<hp:t/></hp:run></hp:p>')

    def section(self, blocks, number):
        landscape = self.w > self.h
        note = ('<hp:autoNumFormat type="DIGIT" userChar="" prefixChar="" suffixChar=")" supscript="0"/><hp:noteLine length="-1" type="SOLID" width="0.12 mm" color="#000000"/>'
                '<hp:noteSpacing betweenNotes="283" belowLine="567" aboveLine="850"/><hp:numbering type="CONTINUOUS" newNum="1"/>')
        # 한글은 용지의 짧은 변을 width 에 적고, 가로 용지는 landscape 로 나타낸다
        sec = ('<hp:run charPrIDRef="0"><hp:secPr id="" textDirection="HORIZONTAL" spaceColumns="1134" tabStop="8000" tabStopVal="4000" tabStopUnit="HWPUNIT" outlineShapeIDRef="1" memoShapeIDRef="0" textVerticalWidthHead="0" masterPageCnt="0">'
               '<hp:grid lineGrid="0" charGrid="0" wonggojiFormat="0"/><hp:startNum pageStartsOn="BOTH" page="0" pic="0" tbl="0" equation="0"/>'
               '<hp:visibility hideFirstHeader="0" hideFirstFooter="0" hideFirstMasterPage="0" border="SHOW_ALL" fill="SHOW_ALL" hideFirstPageNum="0" hideFirstEmptyLine="0" showLineNumber="0"/>'
               '<hp:lineNumberShape restartType="0" countBy="0" distance="0" startNumber="0"/>'
               f'<hp:pagePr landscape="{"NARROWLY" if landscape else "WIDELY"}" width="59528" height="84188" gutterType="LEFT_ONLY"><hp:margin header="2835" footer="2835" gutter="0" left="{self.margin}" right="{self.margin}" top="4252" bottom="4252"/></hp:pagePr>'
               f'<hp:footNotePr>{note}<hp:placement place="EACH_COLUMN" beneathText="0"/></hp:footNotePr><hp:endNotePr>{note}<hp:placement place="END_OF_DOCUMENT" beneathText="0"/></hp:endNotePr>'
               + "".join(f'<hp:pageBorderFill type="{t}" borderFillIDRef="1" textBorder="PAPER" headerInside="0" footerInside="0" fillArea="PAPER"><hp:offset left="1417" right="1417" top="1417" bottom="1417"/></hp:pageBorderFill>' for t in ("BOTH", "EVEN", "ODD"))
               + '</hp:secPr><hp:ctrl><hp:colPr id="" type="NEWSPAPER" layout="LEFT" colCount="1" sameSz="1" sameGap="0"/></hp:ctrl></hp:run>'
               + ('<hp:run charPrIDRef="0"><hp:ctrl><hp:pageNum pos="BOTTOM_CENTER" formatType="DIGIT" sideChar="-"/></hp:ctrl></hp:run>' if number else ""))
        out = [(self.p if b["t"] == "p" else self.table)(b, sec if not i else "") for i, b in enumerate(blocks)]
        return f"{XML}<hs:sec {NS}>{''.join(out)}</hs:sec>"

    def header(self):
        def seven(tag, value):
            return f"<hh:{tag} " + " ".join(f'{lang.lower()}="{value}"' for lang in LANGS) + "/>"

        fonts = "".join(f'<hh:fontface lang="{lang}" fontCnt="2">' + "".join(
            f'<hh:font id="{i}" face="{face}" type="TTF" isEmbedded="0"><hh:typeInfo familyType="FCAT_GOTHIC" weight="6" proportion="4" contrast="0" strokeVariation="1" armStyle="1" letterform="1" midline="1" xHeight="1"/></hh:font>'
            for i, face in enumerate(FONTS)) + "</hh:fontface>" for lang in LANGS)
        fills = ""
        for (borders, bg, thick), i in self.fills.items():
            band = borders.startswith("=")
            edges = "".join(
                f'<hh:{side}Border type="{"SOLID" if e in borders else "NONE"}" width="{"1.0 mm" if band else "0.4 mm" if e in (thick or "") else "0.12 mm"}" color="{NAVY if band else "#000000"}"/>'
                for side, e in (("left", "L"), ("right", "R"), ("top", "T"), ("bottom", "B")))
            brush = f'<hc:fillBrush><hc:winBrush faceColor="{bg}" hatchColor="#999999" alpha="0"/></hc:fillBrush>' if bg else ""
            fills += (f'<hh:borderFill id="{i}" threeD="0" shadow="0" centerLine="NONE" breakCellSeparateLine="0"><hh:slash type="NONE" Crooked="0" isCounter="0"/><hh:backSlash type="NONE" Crooked="0" isCounter="0"/>'
                      f'{edges}<hh:diagonal type="SOLID" width="0.1 mm" color="#000000"/>{brush}</hh:borderFill>')
        chars = "".join(
            f'<hh:charPr id="{i}" height="{round(size * 100)}" textColor="{color}" shadeColor="none" useFontSpace="0" useKerning="0" symMark="NONE" borderFillIDRef="1">'
            f'{seven("fontRef", font)}{seven("ratio", 100)}{seven("spacing", 0)}{seven("relSz", 100)}{seven("offset", 0)}{"<hh:bold/>" if bold else ""}'
            '<hh:underline type="NONE" shape="SOLID" color="#000000"/><hh:strikeout shape="NONE" color="#000000"/><hh:outline type="NONE"/><hh:shadow type="NONE" color="#C0C0C0" offsetX="10" offsetY="10"/></hh:charPr>'
            for (size, bold, font, color), i in self.chars.items())
        paras = ""
        for (align, before, after, indent, line), i in self.paras.items():
            def margin(k):
                unit = lambda v: round(v * 100 * k)
                return (f'<hh:margin><hc:intent value="{unit(-indent)}" unit="HWPUNIT"/><hc:left value="{unit(indent)}" unit="HWPUNIT"/><hc:right value="0" unit="HWPUNIT"/><hc:prev value="{unit(before)}" unit="HWPUNIT"/><hc:next value="{unit(after)}" unit="HWPUNIT"/></hh:margin>'
                        f'<hh:lineSpacing type="PERCENT" value="{line}" unit="HWPUNIT"/>')
            paras += (f'<hh:paraPr id="{i}" tabPrIDRef="0" condense="0" fontLineHeight="0" snapToGrid="1" suppressLineNumbers="0" checked="0"><hh:align horizontal="{ {"L": "LEFT", "C": "CENTER", "R": "RIGHT", "J": "JUSTIFY"}[align] }" vertical="BASELINE"/>'
                      '<hh:heading type="NONE" idRef="0" level="0"/><hh:breakSetting breakLatinWord="KEEP_WORD" breakNonLatinWord="KEEP_WORD" widowOrphan="0" keepWithNext="0" keepLines="0" pageBreakBefore="0" lineWrap="BREAK"/><hh:autoSpacing eAsianEng="0" eAsianNum="0"/>'
                      f'<hp:switch><hp:case hp:required-namespace="http://www.hancom.co.kr/hwpml/2016/HwpUnitChar">{margin(1)}</hp:case><hp:default>{margin(2)}</hp:default></hp:switch>'
                      '<hh:border borderFillIDRef="1" offsetLeft="0" offsetRight="0" offsetTop="0" offsetBottom="0" connect="0" ignoreMargin="0"/></hh:paraPr>')
        heads = "".join(f'<hh:paraHead start="1" level="{n}" align="LEFT" useInstWidth="1" autoIndent="1" widthAdjust="0" textOffsetType="PERCENT" textOffset="50" numFormat="DIGIT" charPrIDRef="4294967295" checkable="0">^{n}.</hh:paraHead>' for n in range(1, 8))
        return (f'{XML}<hh:head {NS} version="1.5" secCnt="1"><hh:beginNum page="1" footnote="1" endnote="1" pic="1" tbl="1" equation="1"/><hh:refList><hh:fontfaces itemCnt="7">{fonts}</hh:fontfaces>'
                f'<hh:borderFills itemCnt="{len(self.fills)}">{fills}</hh:borderFills><hh:charProperties itemCnt="{len(self.chars)}">{chars}</hh:charProperties>'
                '<hh:tabProperties itemCnt="1"><hh:tabPr id="0" autoTabLeft="0" autoTabRight="0"/></hh:tabProperties>'
                f'<hh:numberings itemCnt="1"><hh:numbering id="1" start="0">{heads}</hh:numbering></hh:numberings>'
                f'<hh:paraProperties itemCnt="{len(self.paras)}">{paras}</hh:paraProperties>'
                '<hh:styles itemCnt="1"><hh:style id="0" type="PARA" name="바탕글" engName="Normal" paraPrIDRef="0" charPrIDRef="0" nextStyleIDRef="0" langID="1042" lockForm="0"/></hh:styles></hh:refList>'
                '<hh:compatibleDocument targetProgram="HWP201X"><hh:layoutCompatibility/></hh:compatibleDocument><hh:docOption><hh:linkinfo path="" pageInherit="1" footnoteInherit="0"/></hh:docOption><hh:trackchageConfig flags="56"/></hh:head>')


def build(blocks, title, landscape=False, number=False) -> bytes:
    """서식 하나를 hwpx 로. 묶음의 나머지 파일(판·설정)은 직접 만든 '공문(기안문)' 서식의 것을 쓴다."""
    doc = Doc(landscape)
    section = doc.section(blocks, number)
    day = "2026-12-22T00:00:00Z"
    hpf = (f'{XML}<opf:package {NS} version="" unique-identifier="" id=""><opf:metadata><opf:title>{escape(title)}</opf:title><opf:language>ko</opf:language><opf:meta name="creator" content="text"/>'
           f'<opf:meta name="CreatedDate" content="text">{day}</opf:meta><opf:meta name="ModifiedDate" content="text">{day}</opf:meta></opf:metadata><opf:manifest><opf:item id="header" href="Contents/header.xml" media-type="application/xml"/>'
           '<opf:item id="section0" href="Contents/section0.xml" media-type="application/xml"/><opf:item id="settings" href="settings.xml" media-type="application/xml"/></opf:manifest>'
           '<opf:spine><opf:itemref idref="header" linear="yes"/><opf:itemref idref="section0" linear="yes"/></opf:spine></opf:package>')
    ours = {"Contents/content.hpf": hpf, "Contents/header.xml": doc.header(), "Contents/section0.xml": section, "Preview/PrvText.txt": "\r\n".join(t for t in doc.text if t.strip())[:1000]}
    out = io.BytesIO()
    with zipfile.ZipFile(FILES / "공문(기안문).hwpx") as base, zipfile.ZipFile(out, "w") as z:
        def put(name, data, how=zipfile.ZIP_DEFLATED):
            info = zipfile.ZipInfo(name, (2026, 12, 22, 0, 0, 0))
            info.compress_type = how
            z.writestr(info, data)
        put("mimetype", "application/hwp+zip", zipfile.ZIP_STORED)
        for name in ("version.xml", *ours, "META-INF/container.xml", "META-INF/container.rdf", "META-INF/manifest.xml", "settings.xml"):
            put(name, ours[name].encode("utf-8") if name in ours else base.read(name))
    return out.getvalue()


GROUPS = ["기술이전 서식", "계획·보고", "업무 문서", "공문·대외", "신청·확인 서식", "심의·인사"]                 # 화면에 나오는 차례


def main() -> int:
    from form_defs import FORMS
    items = json.loads((FILES / "forms.json").read_text(encoding="utf-8"))
    made = {f["file"]: f for f in FORMS}
    kept = [f for f in items if f["file"] not in made]
    for f in FORMS:
        (FILES / f["file"]).write_bytes(build(f["blocks"], f["title"], f.get("landscape", False), f.get("number", False)))
        stem = Path(f["file"]).stem
        previews = sorted((p for p in (FILES / "previews").glob("*.png") if p.stem.rpartition("-")[0] == stem), key=lambda p: int(p.stem.rpartition("-")[2]))
        kept.append({**{k: f[k] for k in ("kind", "file", "title", "desc", "guide", "group", "origin", "source")}, "previews": [f"previews/{p.name}" for p in previews]})
    kept.sort(key=lambda f: GROUPS.index(f["group"]))
    (FILES / "forms.json").write_text(json.dumps(kept, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(FORMS)}종을 만들었습니다 (모두 {len(kept)}종)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
