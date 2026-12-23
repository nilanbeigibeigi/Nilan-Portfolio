@echo off
REM AgentGuard Crew - one-click free local demo (Ollama)
cd /d "%~dp0"
chcp 65001 >nul
set MODEL=qwen2.5:7b
set LOG=ollama_run_log.txt
echo AgentGuard Crew - local Ollama demo > %LOG%
echo. >> %LOG%

where ollama >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Ollama is not installed or not on PATH. Get it at https://ollama.com >> %LOG%
  type %LOG%
  pause
  exit /b 1
)

REM Make sure the Ollama server is running
ollama list >nul 2>nul
if errorlevel 1 (
  echo Starting Ollama server... >> %LOG%
  start "" /min ollama serve
  timeout /t 6 /nobreak >nul
)

echo === Models installed === >> %LOG%
ollama list >> %LOG% 2>&1

ollama list | findstr /i /c:"%MODEL%" >nul
if errorlevel 1 (
  echo Downloading %MODEL% ^(about 4.7 GB, one time only^)...
  echo Downloading %MODEL%... >> %LOG%
  ollama pull %MODEL%
)

REM Find Python (conda base, python, or py launcher)
set PY=
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY ( where python >nul 2>nul && set PY=python )
if not defined PY ( where py >nul 2>nul && set PY=py )
if not defined PY (
  echo [ERROR] Python not found. >> %LOG%
  type %LOG%
  pause
  exit /b 1
)
echo Python: %PY% >> %LOG%

%PY% -m pip install -q -r requirements.txt >> %LOG% 2>&1

echo. >> %LOG%
echo === Demo: real local AI agent through AgentGuard === >> %LOG%
set OLLAMA_MODEL=%MODEL%
set PYTHONIOENCODING=utf-8
%PY% demo.py --mode ollama --no-color >> %LOG% 2>&1
echo. >> %LOG%
echo === Done === >> %LOG%
type %LOG%
echo.
echo Saved to %LOG%
pause
