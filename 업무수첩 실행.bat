@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo 파이썬이 설치되어 있지 않습니다. https://www.python.org 에서 설치한 뒤 다시 실행하세요.
    echo 설치할 때 "Add python.exe to PATH" 를 꼭 체크하세요.
    pause
    exit /b 1
)

rem PDF 내용을 읽는 구성 요소(PyMuPDF)를 처음 한 번 설치한다. PDF-Masker 와 같은 .venv 를 쓴다.
if not exist ".venv\Scripts\python.exe" (
    echo 처음 실행: 필요한 구성 요소를 설치합니다. 잠시 기다려 주세요...
    python -m venv .venv
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import pymupdf" >nul 2>nul
    if errorlevel 1 ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)

rem 설치하지 못했어도 PDF 내용 찾기만 빼고 모두 동작한다.
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m worknote
) else (
    start "" pythonw -m worknote
)
