@echo off
cd /d "%~dp0"
python -B demo.py --port 8767 --evidence-demo --open
if errorlevel 1 pause
