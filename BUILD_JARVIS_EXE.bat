@echo off
setlocal
cd /d "%~dp0"
if not exist main.py (
 echo [ERRO] main.py nao encontrado.
 pause
 exit /b 1
)
if not exist "config\jarvis.ico" (
 echo [ERRO] Icone config\jarvis.ico nao encontrado.
 pause
 exit /b 1
)
python -m pip install --upgrade google-genai
if errorlevel 1 (echo [ERRO] Falha ao instalar google-genai.&pause&exit /b 1)

REM Instala a interface Qt no MESMO Python usado para compilar o executavel.
python -m pip install --upgrade PyQt6
if errorlevel 1 (echo [ERRO] Falha ao instalar PyQt6.&pause&exit /b 1)
python -c "from PyQt6.QtCore import QCoreApplication; print(\"PyQt6 OK\")"
if errorlevel 1 (echo [ERRO] PyQt6 nao foi instalado no interpretador correto.&pause&exit /b 1)
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
 echo Instalando PyInstaller...
 python -m pip install pyinstaller
 if errorlevel 1 (echo [ERRO] Falha ao instalar PyInstaller.&pause&exit /b 1)
)
if exist build rmdir /s /q build
if exist dist\JARVIS rmdir /s /q dist\JARVIS
python -m PyInstaller --noconfirm --clean --windowed --onedir --contents-directory . --name JARVIS --icon "config\jarvis.ico" --add-data "main.py;." --add-data "ui.py;." --add-data "core;core" --add-data "actions;actions" --add-data "plugins;plugins" --add-data "memory;memory" --add-data "config;config" --collect-all PyQt6 --collect-submodules PyQt6 --collect-all google --collect-all google.genai --collect-submodules google.genai --collect-all google.api_core --collect-all google.auth main.py
if errorlevel 1 (
 echo.
 echo [ERRO] Build falhou. Veja o log acima.
 pause
 exit /b 1
)
if not exist "dist\JARVIS\JARVIS.exe" (
 echo [ERRO] O executavel nao foi criado.
 pause
 exit /b 1
)
echo.
echo [OK] Aplicativo criado: dist\JARVIS\JARVIS.exe
echo O EXE e windowed: nao abre CMD ao iniciar o JARVIS.
echo Execute INSTALAR_JARVIS_DESKTOP.bat para criar atalhos.
pause
