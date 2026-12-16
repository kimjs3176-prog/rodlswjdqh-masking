@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw >nul 2>nul
if errorlevel 1 (
    echo 파이썬이 설치되어 있지 않습니다. https://www.python.org 에서 설치한 뒤 다시 실행하세요.
    echo 설치할 때 "Add python.exe to PATH" 를 꼭 체크하세요.
    pause
    exit /b 1
)

rem 업무수첩은 파이썬 기본 기능만 쓰므로 따로 설치할 것이 없습니다.
start "" pythonw -m worknote
