@echo off
chcp 65001 >nul
cd /d "%~dp0"

py -3 -c "import streamlit, pandas, requests, bs4, lxml, xlsxwriter" 2>nul
if errorlevel 1 (
    echo [1/2] 필요한 패키지를 설치합니다...
    py -3 -m pip install -r requirements.txt
)

echo [2/2] 가격.묶음 판매 코파일럿을 실행합니다...
py -3 -m streamlit run price_copilot.py
pause
