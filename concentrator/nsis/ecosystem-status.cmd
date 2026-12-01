@echo off
rem The ecosystem concentrator's launcher: runs python -m concentrator with this folder on PYTHONPATH (ecosystem-control#491).
setlocal
set "PYTHONPATH=%~dp0."
python -m concentrator %*
exit /b %ERRORLEVEL%
