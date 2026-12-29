@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Building TransCursor2 distributable package...
python -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name TransCursor2 ^
  --collect-all rapidocr ^
  --exclude-module torch ^
  --exclude-module torchvision ^
  --exclude-module torchaudio ^
  --exclude-module transformers ^
  --exclude-module matplotlib ^
  --exclude-module pandas ^
  --exclude-module scipy ^
  --exclude-module sklearn ^
  --exclude-module paddle ^
  --exclude-module paddleocr ^
  --exclude-module paddlex ^
  --exclude-module numba ^
  --exclude-module librosa ^
  main.py
if errorlevel 1 (
    echo Build failed!
    pause
    exit /b 1
)
echo Build complete: dist\TransCursor2\TransCursor2.exe
pause
