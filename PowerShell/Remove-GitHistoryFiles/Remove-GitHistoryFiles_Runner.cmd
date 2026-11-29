@echo off
setlocal
rem ==========================================================================
rem  Remove-GitHistoryFiles_Runner.cmd
rem  Double-click to run Remove-GitHistoryFiles.ps1 (must be in the same folder).
rem  It asks for the repository's clone URL, then goes step by step and asks
rem  you to type REWRITE and PUSH before it changes anything. No admin rights needed.
rem
rem  Arguments are passed through to the script, e.g.:
rem      Remove-GitHistoryFiles_Runner.cmd -Repo https://github.com/you/your-repo.git -ReportOnly
rem      Remove-GitHistoryFiles_Runner.cmd -Repo https://github.com/you/your-repo.git -DropPatterns *.xcf
rem
rem  Start with -ReportOnly. Don't point a scheduled task at this runner:
rem  it waits for a key press (and the script asks questions anyway).
rem ==========================================================================

set "SCRIPT=%~dp0Remove-GitHistoryFiles.ps1"
if not exist "%SCRIPT%" (
    echo Cannot find "%SCRIPT%".
    echo Keep Remove-GitHistoryFiles_Runner.cmd in the same folder as Remove-GitHistoryFiles.ps1.
    pause
    exit /b 2
)

rem Clear the "downloaded from the internet" flag
powershell.exe -NoProfile -Command "Unblock-File -LiteralPath '%SCRIPT%'" >nul 2>&1

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" %*
set "RC=%errorlevel%"

echo.
echo Remove-GitHistoryFiles finished with exit code %RC%
echo   0 = done (or report only)   1 = stopped or failed (read the message above)   2 = bad option
pause
exit /b %RC%
