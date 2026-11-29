@echo off
setlocal
rem ==========================================================================
rem  Download-BloggerImages_Runner.cmd
rem  Double-click to run Download-BloggerImages.ps1 (must be in the same folder).
rem  The images are saved in a BloggerImages folder next to this file,
rem  unless you pass -OutDir. No admin rights needed.
rem
rem  Arguments are passed through to the script, e.g.:
rem      Download-BloggerImages_Runner.cmd -BlogUrl https://yourblog.blogspot.com
rem      Download-BloggerImages_Runner.cmd -UrlFile mediamanager-urls.txt -Flat
rem
rem  Remember: set your own -BlogUrl in Download-BloggerImages.ps1 first.
rem  Don't point a scheduled task at this runner: it waits for a key press.
rem ==========================================================================

set "SCRIPT=%~dp0Download-BloggerImages.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Download-BloggerImages_Runner.cmd in the same folder as Download-BloggerImages.ps1.
    pause
    exit /b 2
)

rem This folder, without the trailing backslash (a trailing \ before a quote breaks the argument)
set "HERE=%~dp0"
set "HERE=%HERE:~0,-1%"

rem Clear the "downloaded from the internet" flag
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1

rem cmd can't use a \\server\share as its working folder, so tell the script where to save
echo %* | findstr /i /c:"-OutDir" >nul
if errorlevel 1 (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -OutDir "%HERE%\BloggerImages" %*
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
)
set "RC=%errorlevel%"

echo.
echo Download-BloggerImages finished with exit code %RC%
echo   0 = all downloaded   1 = some failed (see manifest.csv)   2 = no images found
pause
exit /b %RC%
