@echo off
setlocal
rem ==========================================================================
rem  Backup-GitHubRepos_Runner.cmd
rem  Double-click to run Backup-GitHubRepos.ps1 (must be in the same folder).
rem  The backup ("Github Full Backup MM-dd-yyyy") is created in THIS folder,
rem  whether it's local (e.g. D:\Backups) or on a NAS share
rem  (e.g. \\YOUR-NAS\Share\Github Backups). No admin rights needed.
rem
rem  Arguments are passed through to the script, e.g.:
rem      Backup-GitHubRepos_Runner.cmd -ExcludeForks
rem      Backup-GitHubRepos_Runner.cmd -UserName someone-else -Force
rem  Pass -Destination yourself to save somewhere other than this folder.
rem
rem  Remember: set your own -UserName in Backup-GitHubRepos.ps1 first.
rem ==========================================================================

set "SCRIPT=%~dp0Backup-GitHubRepos.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Backup-GitHubRepos_Runner.cmd in the same folder as Backup-GitHubRepos.ps1.
    pause
    exit /b 2
)

rem This folder, without the trailing backslash (a trailing \ before a quote breaks the argument)
set "HERE=%~dp0"
set "HERE=%HERE:~0,-1%"

rem Clear the "downloaded from the internet" flag
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1

rem cmd can't use a \\server\share as its working folder, so tell the script where to save
echo %* | findstr /i /c:"-Destination" >nul
if errorlevel 1 (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Destination "%HERE%" %*
) else (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
)
set "RC=%errorlevel%"

echo.
echo Backup-GitHubRepos finished with exit code %RC%
echo   0 = all repos backed up   1 = some repos failed (run it again to retry them)
pause
exit /b %RC%
