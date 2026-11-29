@echo off
setlocal
rem ==========================================================================
rem  Remove-PhotoGps_Runner.cmd
rem  Double-click to run Remove-PhotoGps.ps1 (must be in the same folder).
rem  It asks which folder to clean. Or drag a folder onto this file.
rem  No admin rights needed.
rem
rem  Arguments are passed through to the script, e.g.:
rem      Remove-PhotoGps_Runner.cmd "D:\Photos\Trip" -Check
rem      Remove-PhotoGps_Runner.cmd "D:\Photos\Trip"
rem
rem  Don't point a scheduled task at this runner: it waits for a key press.
rem ==========================================================================

set "SCRIPT=%~dp0Remove-PhotoGps.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Remove-PhotoGps_Runner.cmd in the same folder as Remove-PhotoGps.ps1.
    pause
    exit /b 2
)

rem Clear the "downloaded from the internet" flag
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
set "RC=%errorlevel%"

echo.
echo Remove-PhotoGps finished with exit code %RC%
echo   0 = done   1 = -Check found photos with a location   2 = folder not found   3 = some files couldn't be written
pause
exit /b %RC%
