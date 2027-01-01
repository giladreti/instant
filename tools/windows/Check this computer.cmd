@echo off
title instant - check this computer
cd /d "%~dp0"
if not exist pyproject.toml cd ..\..
call tools\windows\prepare.cmd || (pause & exit /b 1)
echo.
.venv\Scripts\python.exe -X utf8 -m instant doctor --save "what instant found.txt"
if not errorlevel 3 goto end
echo.
echo The newest driver of the graphics chip is the better way. Without one, the processor can draw, far slower:
choice /c YN /m "Fetch the driver for the processor now (from Intel, about 130 MB)"
if errorlevel 2 goto end
uv sync --no-dev --frozen --inexact --extra processor --quiet && .venv\Scripts\python.exe -X utf8 -m instant doctor --save "what instant found.txt"
:end
echo.
echo The same text is in the file "what instant found.txt", to send to whoever gave you instant.
pause
