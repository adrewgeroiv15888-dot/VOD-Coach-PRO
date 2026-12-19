@echo off
REM DEVELOPERS ONLY. End users never need this: they use "VODCoachPRO.exe" / the installer from the release.
cd /d "%~dp0.."
py -3.12 -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat
pip install -r requirements-dev.txt || exit /b 1
python -m pytest -q || exit /b 1
pyinstaller vodcoach.spec --noconfirm || exit /b 1
"dist\VODCoachPRO.exe" --selftest selftest.json --expect-frozen
type selftest.json
