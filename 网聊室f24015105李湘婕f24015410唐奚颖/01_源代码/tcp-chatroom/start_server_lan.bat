@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ==========================================
echo   LAN Server - Multithreaded TCP Chatroom
echo ==========================================
echo.
echo [1/3] Your LAN IPv4 addresses:
ipconfig | findstr /i "IPv4"
echo.
echo [2/3] Adding firewall rule for TCP 8888 ...
netsh advfirewall firewall add rule name="ChatRoom8888" dir=in action=allow protocol=TCP localport=8888 >nul 2>&1
if errorlevel 1 (
  echo   Firewall rule not added. If students cannot connect,
  echo   run this .bat as Administrator, or disable firewall temporarily.
) else (
  echo   Firewall rule OK.
)
echo.
echo [3/3] Starting TCP server on 0.0.0.0:8888 ...
echo   Tell students the IPv4 address shown above and port 8888.
echo   Press Ctrl+C to stop.
echo ==========================================
echo.

set PY=python
python --version >nul 2>&1
if errorlevel 1 (
  py --version >nul 2>&1
  if errorlevel 1 goto NOPYTHON
  set PY=py
)

%PY% server.py --host 0.0.0.0 --port 8888
goto DONE

:NOPYTHON
echo [ERROR] Python not found. Install Python 3.8+ and check "Add Python to PATH".

:DONE
pause
