@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=Join-Path ([Environment]::GetFolderPath('Startup')) 'JARVIS.lnk'; if(Test-Path $p){Remove-Item $p -Force; Write-Host 'Inicializacao automatica removida.'}else{Write-Host 'Atalho de inicializacao nao encontrado.'}"
pause
