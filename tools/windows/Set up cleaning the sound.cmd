@echo off
title instant - set up cleaning the sound
cd /d "%~dp0..\.."
call tools\windows\prepare.cmd || (pause & exit /b 1)
echo This fetches the network that finds voices in the sound of a clip, 45 MB and some 300 MB of tools, and turns it into 27 MB for this computer. It needs some minutes and is done once.
uv sync --no-dev --frozen --inexact --extra sound && uv run --no-project --script tools\sound\model.py
if errorlevel 1 (echo. & echo That did not work. Everything else of instant works without it.) else (echo. & echo Done. Start instant again to use it.)
pause
