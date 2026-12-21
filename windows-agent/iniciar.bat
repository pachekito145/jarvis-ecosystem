@echo off
cd /d "%~dp0"
python -c "import PySide6" 2>nul || python -m pip install PySide6
if errorlevel 1 (pause & exit /b 1)
start "" pythonw jarvis.py
