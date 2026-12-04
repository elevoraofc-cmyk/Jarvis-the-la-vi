@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Instalando o filtro de ruido do JARVIS (onnxruntime)...
py -m pip install onnxruntime
echo.
echo Pronto. Abra o JARVIS normalmente.
pause
