@echo off
setlocal
cd /d "%~dp0"
echo Instalando MSS no Python usado pelo comando python...
python -m pip install --upgrade mss
if errorlevel 1 (
  echo.
  echo ERRO: nao foi possivel instalar com o comando python.
  echo Se o Jarvis usa um ambiente virtual, abra esse ambiente e execute: python -m pip install mss
  pause
  exit /b 1
)
python -c "import mss; print('MSS instalado:', mss.__file__)"
if errorlevel 1 (
  echo Instalacao nao confirmada.
  pause
  exit /b 1
)
echo.
echo Instalacao confirmada. Reinicie o Jarvis e teste a leitura da tela.
pause
