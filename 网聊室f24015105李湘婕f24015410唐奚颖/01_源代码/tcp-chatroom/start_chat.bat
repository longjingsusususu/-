@echo off
cd /d "%~dp0"

set PY=python
python --version >nul 2>&1
if errorlevel 1 (
  py --version >nul 2>&1
  if errorlevel 1 goto NOPYTHON
  set PY=py
)

echo ==========================================
echo   Multithreaded TCP Chatroom
echo ==========================================
echo.
echo Using Python: %PY%
echo Starting server and web bridge...
echo.
echo Web page and TCP port are shown in the window below.
echo (Ports are auto-adjusted if 8080/8888 are already in use.)
echo.
echo Login: just type a nickname. Host and port are auto-filled.
echo Open more browser tabs with different nicknames to demo
echo multi-user chat, private messages and file transfer.
echo.
echo Press Ctrl+C to stop the program.
echo ==========================================
echo.

%PY% run_demo.py

echo.
echo Program stopped.
goto DONE

:NOPYTHON
echo.
echo [ERROR] Python not found.
echo Install Python 3.8+ from https://www.python.org/downloads/
echo Remember to check "Add Python to PATH" during installation.
echo.

:DONE
pause
