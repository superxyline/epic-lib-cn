@echo off
chcp 65001 >nul
REM ============================================
REM  EpicLibCN one-click build (Windows)
REM  Requires: Python 3.9+ (with tkinter, included in python.org installer)
REM ============================================

cd /d "%~dp0"

echo [1/4] Checking PyInstaller...
python -c "import PyInstaller" 2>nul
if errorlevel 1 (
    echo     Installing PyInstaller...
    python -m pip install --quiet pyinstaller
)
if errorlevel 1 (
    echo ERROR: pip install failed. Check your Python environment.
    exit /b 1
)

echo [2/4] Building exe...
python -m PyInstaller --onefile --noconsole --name EpicLibCN epic_lib_cn_gui.py
if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    exit /b 1
)

echo [3/4] Assembling distribution folder...
if exist dist\EpicLibCN rmdir /s /q dist\EpicLibCN
mkdir dist\EpicLibCN\data
copy /y dist\EpicLibCN.exe dist\EpicLibCN\ >nul
copy /y data\community_names.json dist\EpicLibCN\data\ >nul
copy /y data\name_map.json dist\EpicLibCN\data\ >nul

echo [4/4] Done.
echo Output: dist\EpicLibCN\EpicLibCN.exe  (keep the data\ folder beside it)
echo Share:  zip the whole dist\EpicLibCN folder.
