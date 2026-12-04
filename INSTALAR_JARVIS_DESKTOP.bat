@echo off
setlocal
cd /d "%~dp0"
set "PROJ=%CD%"
set "EXE=%PROJ%\dist\JARVIS\JARVIS.exe"
if not exist "%EXE%" (
 echo [ERRO] O aplicativo JARVIS.exe ainda nao existe.
 echo Primeiro execute BUILD_JARVIS_EXE.bat para criar o programa.
 pause
 exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
 "$ws=New-Object -ComObject WScript.Shell; $proj=$env:PROJ; $exe=$env:EXE; $icon=$exe + ',0';" ^
 "$desktop=[Environment]::GetFolderPath('Desktop'); $start=[Environment]::GetFolderPath('StartMenu'); $startup=[Environment]::GetFolderPath('Startup');" ^
 "foreach($folder in @($desktop,(Join-Path $start 'Programs'))){if(!(Test-Path $folder)){New-Item -ItemType Directory -Path $folder -Force|Out-Null}};" ^
 "foreach($path in @((Join-Path $desktop 'JARVIS.lnk'),(Join-Path (Join-Path $start 'Programs') 'JARVIS.lnk'),(Join-Path $startup 'JARVIS.lnk'))){$s=$ws.CreateShortcut($path);$s.TargetPath=$exe;$s.Arguments='';$s.WorkingDirectory=(Join-Path $proj 'dist\JARVIS');$s.IconLocation=$icon;$s.Description='JARVIS AI desktop assistant';$s.WindowStyle=1;$s.Save()};" ^
 "Write-Host 'Atalhos criados com EXE e icone proprio.'"
if errorlevel 1 (
 echo [ERRO] Nao consegui criar os atalhos.
 pause
 exit /b 1
)
echo.
echo [OK] JARVIS instalado: Desktop, Menu Iniciar e Inicializacao do Windows.
echo O atalho aponta diretamente para o EXE grafico, sem CMD e sem icone Python.
echo Para remover somente a inicializacao automatica, execute DESATIVAR_INICIALIZACAO_JARVIS.bat.
pause
