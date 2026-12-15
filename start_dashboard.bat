@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
echo 승강기 시장 대시보드 (관리자 PC 로컬). 이 창을 닫으면 종료됩니다.
py scripts\serve.py %*
pause
