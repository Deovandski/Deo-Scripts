@echo off
setlocal
rem ==========================================================================
rem  Build-MsixStorePackage_Runner.cmd
rem  Runs Build-MsixStorePackage.ps1 (must be in the same folder).
rem  Drag your project folder onto this file, or double-click it and type the
rem  folder when asked. No admin rights needed.
rem
rem  Arguments are passed through to the script, e.g.:
rem      Build-MsixStorePackage_Runner.cmd "C:\Code\MyApp" -DryRun
rem      Build-MsixStorePackage_Runner.cmd "C:\Code\MyApp" -Project src\MyApp\MyApp.csproj
rem
rem  Don't point a scheduled task or a build server at this runner: it waits
rem  for a key press. Run the .ps1 directly there.
rem ==========================================================================

set "SCRIPT=%~dp0Build-MsixStorePackage.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Build-MsixStorePackage_Runner.cmd in the same folder as Build-MsixStorePackage.ps1.
    pause
    exit /b 1
)

rem Clear the "downloaded from the internet" flag
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1

if "%~1"=="" (
    set /p "ROOT=Project folder (or drag it here): "
) else (
    set "ROOT="
)

if defined ROOT (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Root "%ROOT:"=%"
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
)
set "RC=%errorlevel%"

echo.
echo Build-MsixStorePackage finished with exit code %RC%
echo   0 = package built (or -DryRun passed)   1 = something was wrong (see the message above)
pause
exit /b %RC%
