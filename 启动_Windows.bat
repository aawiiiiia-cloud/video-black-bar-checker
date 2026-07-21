@echo off
chcp 65001 >nul 2>&1
cd /d "%~dp0"
start "" /min pythonw check_black_bars_gui.py 2>nul
if errorlevel 1 (
    start "" /min python check_black_bars_gui.py 2>nul
)
