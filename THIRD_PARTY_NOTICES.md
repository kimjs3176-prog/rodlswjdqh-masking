# 제3자 구성 요소 고지

이 프로그램과 배포용 `WorkNote.exe`(서무비서) 에는 아래 구성 요소가 포함되어 있습니다.
각 구성 요소의 저작권은 해당 저작권자에게 있으며, 각자의 라이선스 조건에 따라 사용합니다.
라이선스 전문은 [`licenses/`](licenses/) 폴더와 [`LICENSE`](LICENSE)에 있습니다.
exe 에 실제로 들어간 정확한 버전은 릴리스에 첨부된 `WorkNote-LICENSES.txt` 에서 확인할 수 있습니다.

| 구성 요소 | 용도 | 저작권자 | 라이선스 | 전문 | 소스 |
|---|---|---|---|---|---|
| PyMuPDF / MuPDF | PDF 처리, 교정(redaction), OCR 엔진 | Artifex Software, Inc. | AGPL-3.0 (또는 Artifex 상용 라이선스) | [LICENSE](LICENSE) | https://github.com/pymupdf/PyMuPDF |
| tessdata_fast (kor, eng) | OCR 언어 데이터 (`pdf_masker/tessdata`) | Google LLC 및 Tesseract 기여자 | Apache-2.0 | [licenses/Apache-2.0_tessdata.txt](licenses/Apache-2.0_tessdata.txt) | https://github.com/tesseract-ocr/tessdata_fast |
| openpyxl | 엑셀 읽기·쓰기 | openpyxl 기여자 | MIT | [licenses/openpyxl.txt](licenses/openpyxl.txt) | https://foss.heptapod.net/openpyxl/openpyxl |
| et_xmlfile | openpyxl 의존 구성 요소 | openpyxl 기여자 | MIT | [licenses/et_xmlfile.txt](licenses/et_xmlfile.txt) | https://foss.heptapod.net/openpyxl/et_xmlfile |
| Pillow | 그림 읽기·쓰기 (엑셀 속 그림 유지) | Jeffrey A. Clark 외 (Secret Labs AB, Fredrik Lundh) | MIT-CMU (안에 든 libjpeg-turbo·libpng·zlib·FreeType 등 각 라이선스 포함) | [licenses/Pillow.txt](licenses/Pillow.txt) | https://github.com/python-pillow/Pillow |
| ExcelJS, JSZip, @noble/ciphers, @noble/hashes | 엑셀 메뉴(`worknote/web/excel.html`, 엑셀 로컬)의 파일 읽기·쓰기와 암호 | Guyon Roche, Stuart Knightley 외, Paul Miller | MIT | [licenses/excel-local.txt](licenses/excel-local.txt) | https://github.com/kimjs3176-prog/exel-local |
| SheetJS Community Edition | 엑셀 메뉴의 옛 형식(xls 등) 읽기 | SheetJS LLC | Apache-2.0 | [licenses/excel-local.txt](licenses/excel-local.txt), [Apache-2.0 전문](licenses/Apache-2.0_tessdata.txt) | https://git.sheetjs.com/sheetjs/sheetjs |
| Python | 실행 환경 (exe 에 포함) | Python Software Foundation | PSF License | [licenses/Python.txt](licenses/Python.txt) | https://www.python.org |
| OpenSSL, expat, libffi, zlib, libmpdec 등 | Python 에 포함된 구성 요소 | 각 저작권자 | Apache-2.0, MIT, zlib 등 | [licenses/Python-incorporated.txt](licenses/Python-incorporated.txt) | https://www.python.org/downloads/source/ |
| bzip2 | Python 에 포함된 압축 구성 요소 | Julian Seward | bzip2 License (BSD 계열) | [licenses/bzip2.txt](licenses/bzip2.txt) | https://sourceware.org/bzip2/ |
| XZ Utils (liblzma) | Python 에 포함된 압축 구성 요소 | Lasse Collin 외 | 0BSD / 퍼블릭 도메인 | [licenses/xz.txt](licenses/xz.txt) | https://tukaani.org/xz/ |
| SQLite | Python 에 포함된 자료 저장 구성 요소 | D. Richard Hipp 외 | 퍼블릭 도메인 | — | https://www.sqlite.org/copyright.html |
| Microsoft Visual C++ 런타임 | Python·MuPDF 실행에 필요한 시스템 라이브러리 | Microsoft Corporation | Microsoft 재배포 허용 조건 | — | https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files |
| PyInstaller 부트로더·실행기 | exe 실행기 (PyInstaller 본체는 포함되지 않음) | PyInstaller 개발팀 | GPL-2.0 + 부트로더 예외 (결과물 라이선스 제약 없음) | [licenses/PyInstaller.txt](licenses/PyInstaller.txt) | https://github.com/pyinstaller/pyinstaller |

## MuPDF 내부 구성 요소

PyMuPDF 에 들어 있는 MuPDF(이 빌드는 MuPDF 1.28.6)는 아래 라이브러리를 포함합니다.
라이선스 전문은 MuPDF 소스의 `thirdparty` 폴더에서 가져와 [`licenses/mupdf/`](licenses/mupdf/)에 넣었습니다.

| 라이브러리 | 라이선스 | 전문 |
|---|---|---|
| FreeType | FreeType License | [licenses/mupdf/freetype.txt](licenses/mupdf/freetype.txt) |
| HarfBuzz | MIT ("Old MIT") | [licenses/mupdf/harfbuzz.txt](licenses/mupdf/harfbuzz.txt) |
| Little CMS (lcms2) | MIT | [licenses/mupdf/lcms2.txt](licenses/mupdf/lcms2.txt) |
| libjpeg | IJG License | [licenses/mupdf/libjpeg.txt](licenses/mupdf/libjpeg.txt) |
| OpenJPEG | BSD-2-Clause | [licenses/mupdf/openjpeg.txt](licenses/mupdf/openjpeg.txt) |
| zlib | zlib License | [licenses/mupdf/zlib.txt](licenses/mupdf/zlib.txt) |
| Brotli | MIT | [licenses/mupdf/brotli.txt](licenses/mupdf/brotli.txt) |
| Gumbo | Apache-2.0 | [licenses/mupdf/gumbo-parser.txt](licenses/mupdf/gumbo-parser.txt) |
| Tesseract | Apache-2.0 | [licenses/mupdf/tesseract.txt](licenses/mupdf/tesseract.txt) |
| Leptonica | BSD-2-Clause | [licenses/mupdf/leptonica.txt](licenses/mupdf/leptonica.txt) |
| MuJS | ISC | [licenses/mupdf/mujs.txt](licenses/mupdf/mujs.txt) |
| cmark-gfm | BSD-2-Clause 외 | [licenses/mupdf/cmark-gfm.txt](licenses/mupdf/cmark-gfm.txt) |
| Zint | BSD-3-Clause | [licenses/mupdf/zint.txt](licenses/mupdf/zint.txt) |
| ZXing-C++ | Apache-2.0 | [licenses/mupdf/zxing-cpp.txt](licenses/mupdf/zxing-cpp.txt) |
| jbig2dec, extract | AGPL-3.0 (Artifex) | [LICENSE](LICENSE) |

## 확인 방법

배포용 exe 를 만들 때마다 `tools/check_bundle.py` 가 exe 안의 모든 파이썬 패키지와 실행 파일을 꺼내 보고,
이 문서에 고지되지 않은 구성 요소가 들어 있으면 빌드를 실패시킵니다.

## 저장소에만 들어 있는 자료 (exe 에는 포함되지 않음)

| 자료 | 용도 | 저작권자 | 라이선스 | 출처 |
|---|---|---|---|---|
| frontend-design 스킬 (`.claude/skills/frontend-design/`) | Claude Code 로 화면을 고칠 때 따르는 디자인 지침 | Anthropic, PBC | Apache-2.0 (`.claude/skills/frontend-design/LICENSE.txt`) | https://github.com/anthropics/skills (커밋 e4bb5d9) |

## 서무비서 화면과 서식

위 구성 요소 외에 아래 구성 요소가 포함되어 있습니다. 한글(.hwp) 읽기는 직접 만든 코드(`worknote/hwp.py`)로 합니다.

| 구성 요소 | 용도 | 저작권자 | 라이선스 | 전문 | 소스 |
|---|---|---|---|---|---|
| Pretendard 1.3.9 | 화면 글꼴 (`worknote/web/fonts`) | Kil Hyung-jin | SIL Open Font License 1.1 | [worknote/web/fonts/OFL.txt](worknote/web/fonts/OFL.txt) | https://github.com/orioncactus/pretendard |
| 나눔손글씨 펜 (Nanum Pen Script) | 포스트잇 글씨 (`worknote/web/fonts`, woff2 로 바꿔 담음) | NHN Corporation, Sandoll Communications | SIL Open Font License 1.1 | [worknote/web/fonts/OFL-NanumPen.txt](worknote/web/fonts/OFL-NanumPen.txt) | https://hangeul.naver.com/font |

### 서무비서의 한글 서식 (`worknote/form_files/`)

서식 보관함의 한글(hwpx) 서식 가운데 46종은 아래 공개 저장소의 서식 틀을 바탕으로, 내용을 일반 공공기관용 자리표시(○○)로 새로 채우고 색과 정렬을 고친 것입니다.
"법령 서식" 6종은 국가공무원 등 직무발명의 처분ㆍ관리 및 보상 등에 관한 규정 시행규칙과 국유재산법 시행규칙의 별지 서식을 옮긴 것으로, 법령은 저작권법 제7조에 따라 보호받지 않는 저작물입니다.
색과 칸 너비는 새로 정했고, 원문은 국가법령정보센터(https://www.law.go.kr)에 있습니다. 공문(기안문)·회신 공문과 계약·심의·서약 서식 18종은 직접 만들었습니다.
어느 서식이 어느 틀에서 왔는지는 `worknote/form_files/forms.json` 과 서식 미리보기 아래에 적혀 있습니다.
"HWPX"는 한글과컴퓨터의 문서 형식이며, 이 프로그램은 한글과컴퓨터와 관계가 없습니다.

| 서식 틀 | 쓴 곳과 고친 것 | 저작권자 | 라이선스 | 전문 | 소스 |
|---|---|---|---|---|---|
| school-gongmun-plugin | 보고서·회의록·보도자료·신청서 계열의 틀(색 제목 띠, 장 띠, 번호 상자) | © 2026 school-gongmun contributors | MIT | [licenses/forms/school-gongmun-plugin.txt](licenses/forms/school-gongmun-plugin.txt) | https://github.com/seungyeon980808-pixel/school-gongmun-plugin |
| hwpx-reporter | 검토 보고서의 틀 | © 2026 Eum-Jium, SeungJun Lee (@tmdwnsdl) | MIT | [licenses/forms/hwpx-reporter.txt](licenses/forms/hwpx-reporter.txt) | https://github.com/Eum-Jium/hwpx-reporter |
| gongyong-hwpx | 현안 보고서의 틀 (로고 그림을 빼고 고침) | © 2026 gongyong-hwpx contributors | MIT | [licenses/forms/gongyong-hwpx.txt](licenses/forms/gongyong-hwpx.txt) | https://github.com/Good-Intention/gongyong-hwpx |
| hwpx-kit | 사업 계획서의 틀 (내용을 새로 채우고 색을 고침) | © 2026 6aneffy | Apache-2.0 | [licenses/forms/hwpx-kit.txt](licenses/forms/hwpx-kit.txt) | https://github.com/6aneffy/hwpx-kit |
| hwpx-skills | 시스템 구축 계획서·지적사항 조치 계획의 틀 (로고 그림을 빼고 고침) | © 2026 redasdm | MIT | [licenses/forms/hwpx-skills.txt](licenses/forms/hwpx-skills.txt) | https://github.com/redasdm/hwpx-skills |
| hwpx_new | 행사 운영 계획의 틀 | © 2026 ZZombie04 | MIT | [licenses/forms/hwpx_new.txt](licenses/forms/hwpx_new.txt) | https://github.com/ZZombie04/hwpx_new |
| kist-aix-hwpx | 업무용 표 서식 모음 원본 | © 2026 Minsoo Kim | MIT | [licenses/forms/kist-aix-hwpx.txt](licenses/forms/kist-aix-hwpx.txt) | https://github.com/kist-aix/hwpx |
| dooray-weekly | 주간 주요 업무 보고 원본 | © 2026 Jehyun Lee | MIT | [licenses/forms/dooray-weekly.txt](licenses/forms/dooray-weekly.txt) | https://github.com/jehyunlee/dooray-weekly |
| hangeul-gosu | 사업 계획서(도식형)·추진 계획 보고·성과 보고서·행사 안내를 짠 엔진 (엔진은 넣지 않음, 그림·로고를 빼고 고침) | © 2026 유영재 (yoorrard) | MIT | [licenses/forms/hangeul-gosu.txt](licenses/forms/hangeul-gosu.txt) | https://github.com/yoorrard/hangeul-gosu |
| gongmun | 업무협약 체결 계획의 틀 (제목 선을 남색으로 바꾸고 날짜 줄을 고침) | © 2026 JHyeok5 | Apache-2.0 | [licenses/forms/gongmun.txt](licenses/forms/gongmun.txt) | https://github.com/JHyeok5/gongmun |
| python-hwpx-automation | 연간 추진계획의 틀 (머리말 글을 고치고 내용을 새로 채움) | © 2025-2026 airmang | Apache-2.0 | [licenses/forms/python-hwpx-automation.txt](licenses/forms/python-hwpx-automation.txt) | https://github.com/airmang/python-hwpx-automation |
| modoo-approval | 휴가·시간외근무 신청서, 업무 협조전, 품의서, 수입 결의서, 현금출납부, 교육 결과 보고서의 항목 구성 (모양은 새로 짬) | © 2026 사회복지사 최영경 | MIT | [licenses/forms/modoo-approval.txt](licenses/forms/modoo-approval.txt) | https://github.com/cyk0009-pixel/modoo-approval |
| bogoseo | 한 장 보고서의 항목 구성 (모양은 새로 짬) | © 2026 Rion Hwang | MIT | [licenses/forms/bogoseo.txt](licenses/forms/bogoseo.txt) | https://github.com/RionHwang0/bogoseo |
| hwpx-report-skill | 현황 보고서(지표형)의 항목 구성 (모양은 새로 짬) | © 2026 hwpx-report-skill contributors | MIT | [licenses/forms/hwpx-report-skill.txt](licenses/forms/hwpx-report-skill.txt) | https://github.com/BooleanHR/hwpx-report-skill |
