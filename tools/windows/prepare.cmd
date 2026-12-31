@echo off
rem Fetches uv, Python and the parts that instant needs, once; afterwards this takes a second. Everything stays in this folder and in the person's own profile.
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul && goto parts
echo instant needs the program uv, which fetches Python and everything else. It is fetched now, from its makers, astral.sh.
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol='Tls12'; irm https://astral.sh/uv/install.ps1 | iex"
where uv >nul 2>nul || (echo. & echo uv could not be fetched. Is this computer online? & exit /b 1)
:parts
set "quiet=--quiet"
if not exist .venv\Scripts\instant.exe set "quiet=" & echo The first start fetches Python and the parts of instant. That takes some minutes, once.
uv sync --no-dev --frozen --inexact %quiet% && exit /b 0
if exist .venv\Scripts\instant.exe exit /b 0
echo. & echo The parts could not be fetched. Is this computer online, and is there 2 GB of free room?
exit /b 1
