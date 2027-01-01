@echo off
title instant - close this window to end it
cd /d "%~dp0"
if not exist pyproject.toml cd ..\..
call tools\windows\prepare.cmd || (pause & exit /b 1)
echo One moment: instant asks for the folder of your clips, then your browser opens. Close this window when you are done.
if "%~1"=="" (.venv\Scripts\python.exe -X utf8 -m instant web --choose) else (.venv\Scripts\python.exe -X utf8 -m instant web "%~1" --choose)
if errorlevel 1 pause
