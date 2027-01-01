@echo off
title instant - set up finding people
cd /d "%~dp0"
if not exist pyproject.toml cd ..\..
call tools\windows\prepare.cmd || (pause & exit /b 1)
echo This fetches the networks that find and follow people, about 1 GB, and turns them into about 110 MB for this computer. It needs some minutes and is done once.
uv sync --no-dev --frozen --inexact --extra track && uv run --no-project --script tools\track\models.py people
if errorlevel 1 (echo. & echo That did not work. Everything else of instant works without it.) else (echo. & echo Done. Start instant again to use it.)
pause
