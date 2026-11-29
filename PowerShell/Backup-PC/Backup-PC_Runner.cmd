@echo off
setlocal
rem ==========================================================================
rem  Backup-PC_Runner.cmd
rem  Double-click to run Backup-PC.ps1 (must be in the same folder) as
rem  Administrator. Works whether this folder is local (e.g. C:\Scripts) or on
rem  the NAS share itself (e.g. \\YOUR-NAS\Share\PC Backup).
rem
rem  Arguments are passed through to the script, e.g.:
rem      Backup-PC_Runner.cmd -DryRun
rem      Backup-PC_Runner.cmd -KeepLast 8
rem  For arguments that need quotes, run Backup-PC.ps1 from PowerShell instead
rem  (see README.md).
rem
rem  Remember: set your own -DestinationRoot in Backup-PC.ps1 first.
rem ==========================================================================

set "SCRIPT=%~dp0Backup-PC.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Backup-PC_Runner.cmd in the same folder as Backup-PC.ps1.
    pause
    exit /b 2
)

rem Re-launch elevated if we aren't already running as Administrator
net session >nul 2>&1
if errorlevel 1 (
    echo Requesting administrator rights...
    if "%~1"=="" (
        powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    ) else (
        powershell.exe -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
    )
    exit /b
)

rem Clear the "downloaded from the internet" flag, then run the backup
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
set "RC=%errorlevel%"

echo.
echo Backup-PC finished with exit code %RC%
echo   0 = clean   3 = completed, some files skipped   1 or 2 = failed (see the logs)
pause
exit /b %RC%
