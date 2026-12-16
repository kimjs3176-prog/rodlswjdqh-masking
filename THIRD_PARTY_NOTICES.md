# 제3자 구성 요소 고지

이 프로그램과 배포용 `PDF-Masker.exe` 에는 아래 구성 요소가 포함되어 있습니다.
각 구성 요소의 저작권은 해당 저작권자에게 있으며, 각자의 라이선스 조건에 따라 사용합니다.
라이선스 전문은 [`licenses/`](licenses/) 폴더와 [`LICENSE`](LICENSE)에 있습니다.
exe 에 실제로 들어간 정확한 버전은 프로그램의 **정보·라이선스** 버튼 또는 릴리스에 첨부된 `LICENSES.txt` 에서 확인할 수 있습니다.

| 구성 요소 | 용도 | 저작권자 | 라이선스 | 전문 | 소스 |
|---|---|---|---|---|---|
| PyMuPDF / MuPDF | PDF 처리, 교정(redaction), OCR 엔진 | Artifex Software, Inc. | AGPL-3.0 (또는 Artifex 상용 라이선스) | [LICENSE](LICENSE) | https://github.com/pymupdf/PyMuPDF |
| tessdata_fast (kor, eng) | OCR 언어 데이터 (`pdf_masker/tessdata`) | Google LLC 및 Tesseract 기여자 | Apache-2.0 | [licenses/Apache-2.0_tessdata.txt](licenses/Apache-2.0_tessdata.txt) | https://github.com/tesseract-ocr/tessdata_fast |
| openpyxl | 엑셀 읽기·쓰기 | openpyxl 기여자 | MIT | [licenses/openpyxl.txt](licenses/openpyxl.txt) | https://foss.heptapod.net/openpyxl/openpyxl |
| et_xmlfile | openpyxl 의존 구성 요소 | openpyxl 기여자 | MIT | [licenses/et_xmlfile.txt](licenses/et_xmlfile.txt) | https://foss.heptapod.net/openpyxl/et_xmlfile |
| Pillow | 그림 읽기·쓰기 (엑셀 속 그림 유지) | Jeffrey A. Clark 외 (Secret Labs AB, Fredrik Lundh) | MIT-CMU (안에 든 libjpeg-turbo·libpng·zlib·FreeType 등 각 라이선스 포함) | [licenses/Pillow.txt](licenses/Pillow.txt) | https://github.com/python-pillow/Pillow |
| tkinterdnd2 | 끌어다 놓기 | Philippe Gagné 외 | MIT | [licenses/tkinterdnd2.txt](licenses/tkinterdnd2.txt) | https://github.com/Eliav2/tkinterdnd2 |
| tkdnd | 끌어다 놓기 (tkinterdnd2 에 포함) | Georgios Petasis 외 | BSD 계열 (Tcl 라이선스) | [licenses/tkdnd.txt](licenses/tkdnd.txt) | https://github.com/petasis/tkdnd |
| Python | 실행 환경 (exe 에 포함) | Python Software Foundation | PSF License | [licenses/Python.txt](licenses/Python.txt) | https://www.python.org |
| OpenSSL, expat, libffi, zlib, libmpdec 등 | Python 에 포함된 구성 요소 | 각 저작권자 | Apache-2.0, MIT, zlib 등 | [licenses/Python-incorporated.txt](licenses/Python-incorporated.txt) | https://www.python.org/downloads/source/ |
| bzip2 | Python 에 포함된 압축 구성 요소 | Julian Seward | bzip2 License (BSD 계열) | [licenses/bzip2.txt](licenses/bzip2.txt) | https://sourceware.org/bzip2/ |
| XZ Utils (liblzma) | Python 에 포함된 압축 구성 요소 | Lasse Collin 외 | 0BSD / 퍼블릭 도메인 | [licenses/xz.txt](licenses/xz.txt) | https://tukaani.org/xz/ |
| Microsoft Visual C++ 런타임 | Python·MuPDF 실행에 필요한 시스템 라이브러리 | Microsoft Corporation | Microsoft 재배포 허용 조건 | — | https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files |
| Tcl/Tk | 화면 구성 (exe 에 포함) | Regents of the University of California 외 | BSD 계열 (Tcl 라이선스) | [licenses/Tcl-Tk.txt](licenses/Tcl-Tk.txt) | https://www.tcl-lang.org |
| libtommath | Tcl 9 에 포함된 큰 수 계산 라이브러리 | LibTom Projects | The LibTom License (Unlicense) | [licenses/libtommath.txt](licenses/libtommath.txt) | https://github.com/libtom/libtommath |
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

## 업무수첩 (`WorkNote.exe`)

업무수첩에는 위 표의 Python·PyInstaller 부트로더와 PyMuPDF / MuPDF(파일 찾기에서 PDF 글자를 읽는 데 사용, AGPL-3.0, 아래 「MuPDF 내부 구성 요소」 포함) 외에 아래 구성 요소가 포함되어 있습니다. 한글(.hwp) 읽기는 직접 만든 코드(`worknote/hwp.py`)로 합니다.

| 구성 요소 | 용도 | 저작권자 | 라이선스 | 전문 | 소스 |
|---|---|---|---|---|---|
| Pretendard 1.3.9 | 화면 글꼴 (`worknote/web/fonts`) | Kil Hyung-jin | SIL Open Font License 1.1 | [worknote/web/fonts/OFL.txt](worknote/web/fonts/OFL.txt) | https://github.com/orioncactus/pretendard |
