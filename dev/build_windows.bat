@echo off
setlocal
REM Developer build. Mirrors the CI prerequisites; releases are built by GitHub Actions.
cd /d "%~dp0.."

where py >nul 2>nul || (echo Python launcher not found.& exit /b 1)
where go >nul 2>nul || (echo Go is required to build the CS2 replay parser.& exit /b 1)
where node >nul 2>nul || (echo Node.js is required to build the 3D viewer.& exit /b 1)
where npm >nul 2>nul || (echo npm is required to build the 3D viewer.& exit /b 1)

py -3.12 -m venv .venv || exit /b 1
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip || exit /b 1
pip install -r requirements-dev.txt || exit /b 1
python -m pip install pip-audit || exit /b 1
pip-audit -r requirements-dev.txt -r requirements-media.txt || exit /b 1
ruff check vodcoach run_app.py || exit /b 1

pushd tools\cs2-replay-viewer\backend
go mod tidy || exit /b 1
go test ./... || exit /b 1
go vet ./... || exit /b 1
go build -trimpath -ldflags "-s -w" -o ..\cs2-parser.exe . || exit /b 1
popd

pushd tools\cs2-replay-viewer\frontend
npm install --no-audit --no-fund || exit /b 1
npm audit --audit-level=high || exit /b 1
if not exist ..\node_modules (
  mklink /J ..\node_modules "%CD%\node_modules" || exit /b 1
)
npm run typecheck || exit /b 1
npm run build || exit /b 1
popd

powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_source2viewer.ps1 || exit /b 1

pushd tools\uitest
npm ci || exit /b 1
npm audit --audit-level=high || exit /b 1
popd

python -m pytest -q || exit /b 1
pyinstaller vodcoach.spec --noconfirm || exit /b 1

"dist\VODCoachPRO.exe" --selftest selftest.json --expect-frozen
if errorlevel 1 exit /b 1
type selftest.json
exit /b 0
