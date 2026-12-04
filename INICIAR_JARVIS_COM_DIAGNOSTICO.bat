@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Iniciando JARVIS com diagnostico. Nao feche esta janela se houver erro.
echo.
py main.py
echo.
echo O JARVIS encerrou. Se apareceu erro, envie uma foto desta janela.
echo Verifique tambem o arquivo jarvis_erro.txt nesta mesma pasta.
pause
