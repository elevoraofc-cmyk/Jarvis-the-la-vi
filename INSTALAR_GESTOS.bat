@echo off
title JARVIS - Instalar reconhecimento de maos
cd /d "%~dp0"
echo Instalando o MediaPipe para o reconhecimento das maos do JARVIS...
py -m pip install mediapipe
if errorlevel 1 (
  echo.
  echo Nao foi possivel instalar automaticamente. Confira se o Python e compativel com o MediaPipe.
  pause
  exit /b 1
)
echo.
echo Instalacao concluida. Abra novamente a mesa com: py abrir_mesa.py
pause
