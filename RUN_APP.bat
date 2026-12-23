@echo off
setlocal
cd /d "%~dp0"
echo ===============================================
echo ICICI BANK — BRANCH OPERATIONS MANAGEMENT
echo INDEPENDENT ICICI BANK THEMED DEMO WEBSITE
echo ===============================================
echo.
where py >nul 2>nul
if errorlevel 1 goto UsePython
start "ICICI Bank Demo Portal" cmd /k py -3 app.py
goto OpenBrowser
:UsePython
where python >nul 2>nul
if errorlevel 1 goto NoPython
start "ICICI Bank Demo Portal" cmd /k python app.py
goto OpenBrowser
:NoPython
echo Python was not found. Install Python 3.10 or later and select Add Python to PATH.
pause
exit /b 1
:OpenBrowser
timeout /t 3 /nobreak >nul
start "" http://127.0.0.1:8765
endlocal
