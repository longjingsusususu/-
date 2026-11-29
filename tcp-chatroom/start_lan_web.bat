@echo off
chcp 65001 >nul
cd /d "%~dp0"

set PY=python
python --version >nul 2>&1
if errorlevel 1 (
  py --version >nul 2>&1
  if errorlevel 1 goto NOPYTHON
  set PY=py
)

echo ==========================================
echo   LAN Web Chatroom (all-in-one)
echo ==========================================
echo.
echo Allowing TCP 8888 and 8080 through firewall...
netsh advfirewall firewall add rule name="ChatRoom8888" dir=in action=allow protocol=TCP localport=8888 >nul 2>&1
netsh advfirewall firewall add rule name="ChatRoom8080" dir=in action=allow protocol=TCP localport=8080 >nul 2>&1
echo.
echo Your LAN IPv4 address:
ipconfig | findstr /i "IPv4"
echo.
echo Teacher machine: this window runs BOTH the TCP server and the web page.
echo Students: open the URL shown in the window below (use the IPv4 above).
echo Press Ctrl+C to stop.
echo ==========================================
echo.

%PY% run_demo.py --host 0.0.0.0
goto DONE

:NOPYTHON
echo [ERROR] Python not found. Install Python 3.8+ and check "Add Python to PATH".

:DONE
pause
