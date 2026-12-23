@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (set "PY=python") else (set "PY=py -3")
%PY% -c "import sys; assert sys.version_info >= (3,11)" || goto fail
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
set "V=%CD%\.venv\Scripts\python.exe"
"%V%" -m pip install -r requirements.txt || goto fail
set "HANDU_TEST_BROWSER=1"
"%V%" -m unittest discover -s tests -v || goto fail
"%V%" handu.py setup || goto fail
echo.
echo To register the MCP server in Claude Code, run the following command:
echo claude mcp add --scope user --transport stdio handu-flow-ui -- "%V%" "%CD%\handu.py" serve
echo.
pause
exit /b 0
:fail
echo Setup stopped. Check Python 3.11+, Chrome, network and the message above.
pause
exit /b 1
