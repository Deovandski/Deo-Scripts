@echo off
setlocal
rem ==========================================================================
rem  Resize-Photos_Runner.cmd
rem  Double-click to run Resize-Photos.ps1 (must be in the same folder).
rem  It asks which folder to resize. Or drag a folder onto this file.
rem  Pictures are replaced in place unless you pass -OutDir. No admin rights needed.
rem
rem  Arguments are passed through to the script, e.g.:
rem      Resize-Photos_Runner.cmd "D:\Photos\Trip" -Check
rem      Resize-Photos_Runner.cmd "D:\Photos\Trip" -OutDir "D:\Photos\Trip-web"
rem      Resize-Photos_Runner.cmd "D:\Photos\Trip" -MaxSize 1920 -Quality 85
rem
rem  Don't point a scheduled task at this runner: it waits for a key press.
rem ==========================================================================

set "SCRIPT=%~dp0Resize-Photos.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Resize-Photos_Runner.cmd in the same folder as Resize-Photos.ps1.
    pause
    exit /b 2
)

rem Clear the "downloaded from the internet" flag
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
set "RC=%errorlevel%"

echo.
echo Resize-Photos finished with exit code %RC%
echo   0 = done   1 = -Check found pictures over the size   2 = bad folder or option   3 = some pictures failed
pause
exit /b %RC%
