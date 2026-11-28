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
| tkinterdnd2 | 끌어다 놓기 | Philippe Gagné 외 | MIT | [licenses/tkinterdnd2.txt](licenses/tkinterdnd2.txt) | https://github.com/Eliav2/tkinterdnd2 |
| tkdnd | 끌어다 놓기 (tkinterdnd2 에 포함) | Georgios Petasis 외 | BSD 계열 (Tcl 라이선스) | [licenses/tkdnd.txt](licenses/tkdnd.txt) | https://github.com/petasis/tkdnd |
| Python | 실행 환경 (exe 에 포함) | Python Software Foundation | PSF License | [licenses/Python.txt](licenses/Python.txt) | https://www.python.org |
| Tcl/Tk | 화면 구성 (exe 에 포함) | Regents of the University of California 외 | BSD 계열 (Tcl 라이선스) | [licenses/Tcl-Tk.txt](licenses/Tcl-Tk.txt) | https://www.tcl-lang.org |
| PyInstaller 부트로더 | exe 실행기 | PyInstaller 개발팀 | GPL-2.0 + 부트로더 예외 (결과물 라이선스 제약 없음) | [licenses/PyInstaller.txt](licenses/PyInstaller.txt) | https://github.com/pyinstaller/pyinstaller |

## MuPDF 내부 구성 요소

PyMuPDF 에 들어 있는 MuPDF 는 다음 라이브러리를 포함합니다. 각 라이브러리의 저작권 고지와 라이선스 전문은
MuPDF 소스의 [`thirdparty`](https://github.com/ArtifexSoftware/mupdf/tree/master/thirdparty) 폴더와
PyMuPDF 소스 배포본(https://pypi.org/project/PyMuPDF/#files)에 있습니다.

FreeType (FreeType License), HarfBuzz (MIT), jbig2dec (AGPL-3.0), Little CMS (MIT), libjpeg (IJG),
OpenJPEG (BSD-2-Clause), zlib (zlib), Gumbo (Apache-2.0), Tesseract (Apache-2.0), Leptonica (BSD-2-Clause), extract (AGPL-3.0)
