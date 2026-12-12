@echo off
rem Windows launcher for start.sh: runs it in Git Bash with the same options, for example  start.cmd --full
rem Works from PowerShell (.\start.cmd), Command Prompt, or a double-click in Explorer.
setlocal
set "BASH="
for %%G in ("%ProgramFiles%\Git\bin\bash.exe" "%ProgramFiles(x86)%\Git\bin\bash.exe" "%LocalAppData%\Programs\Git\bin\bash.exe") do (
  if not defined BASH if exist "%%~G" set "BASH=%%~G"
)
if not defined BASH (
  echo Git Bash was not found. Install Git for Windows ^(winget install -e --id Git.Git^), then run this again.
  pause
  exit /b 1
)
cd /d "%~dp0"
"%BASH%" "%~dp0start.sh" %*
set "RC=%ERRORLEVEL%"
rem A double-click opens a window that would close at once and hide the message.
echo %CMDCMDLINE% | find /i "/c" >nul && pause
exit /b %RC%
