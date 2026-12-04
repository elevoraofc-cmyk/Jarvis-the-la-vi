@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Abrindo o JARVIS com o console visivel. Se der erro, ele aparece aqui.
py main.py
echo.
echo ---- O JARVIS fechou. O erro (se houve) esta acima e em jarvis_erro.txt ----
pause
