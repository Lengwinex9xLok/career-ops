@echo off
cd /d "%~dp0"
python -B demo.py --port 8766 --open
if errorlevel 1 pause
