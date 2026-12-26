@echo off
setlocal
cd /d "%~dp0"
if not exist "pak01_dir.vpk" (
 echo Extract both files into the CS2 game\csgo folder and run again.
 pause
 exit /b 1
)
where py >nul 2>nul
if errorlevel 1 (
 python collect_agents.py --output "%USERPROFILE%\Downloads\VOD_agents.zip"
) else (
 py -3 collect_agents.py --output "%USERPROFILE%\Downloads\VOD_agents.zip"
)
pause
