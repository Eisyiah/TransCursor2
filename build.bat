@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Building slim TransCursor2 distributable package...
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
  --exclude-module cryptography ^
  --exclude-module tkinter ^
  --exclude-module unittest ^
  --exclude-module pydoc ^
  --exclude-module PyQt6.QtNetwork ^
  --exclude-module PyQt6.QtSql ^
  --exclude-module PyQt6.QtXml ^
  --exclude-module PyQt6.QtOpenGL ^
  --exclude-module PyQt6.QtOpenGLWidgets ^
  --exclude-module PyQt6.QtQml ^
  --exclude-module PyQt6.QtQuick ^
  --exclude-module PyQt6.QtQuickWidgets ^
  --exclude-module PyQt6.QtMultimedia ^
  --exclude-module PyQt6.QtMultimediaWidgets ^
  --exclude-module PyQt6.QtWebEngineCore ^
  --exclude-module PyQt6.QtWebEngineWidgets ^
  --exclude-module PyQt6.QtPdf ^
  --exclude-module PyQt6.QtBluetooth ^
  --exclude-module PyQt6.QtPositioning ^
  --exclude-module PyQt6.QtSensors ^
  --exclude-module PyQt6.QtSerialPort ^
  --exclude-module PyQt6.QtTest ^
  --exclude-module PyQt6.QtDBus ^
  --exclude-module PyQt6.QtDesigner ^
  --exclude-module PyQt6.QtHelp ^
  main.py
if errorlevel 1 (
    echo Build failed!
    pause
    exit /b 1
)
echo Pruning unused Qt6 translations and opencv ffmpeg binaries...
if exist "dist\TransCursor2\_internal\PyQt6\Qt6\translations" rmdir /s /q "dist\TransCursor2\_internal\PyQt6\Qt6\translations"
del /q "dist\TransCursor2\_internal\cv2\opencv_videoio_ffmpeg*.dll" 2>nul
echo Build complete: dist\TransCursor2\TransCursor2.exe
pause
