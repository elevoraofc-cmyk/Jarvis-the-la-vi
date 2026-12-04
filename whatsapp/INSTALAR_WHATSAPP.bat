@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  Instalando os componentes do WhatsApp do JARVIS...
echo.
where node >nul 2>nul
if errorlevel 1 (
  echo  [ERRO] O Node.js nao esta instalado.
  echo  Baixe a versao LTS em https://nodejs.org , instale e rode este arquivo de novo.
  echo.
  pause
  exit /b 1
)
call npm install --omit=dev --no-audit --no-fund
echo.
echo  Pronto. Abra o JARVIS e diga: "conectar o WhatsApp".
pause
