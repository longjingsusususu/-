@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 一键局域网聊天室测试

set PY=python
python --version >nul 2>&1
if errorlevel 1 (
  py --version >nul 2>&1
  if errorlevel 1 goto NOPYTHON
  set PY=py
)

echo ==========================================
echo   一键局域网聊天室测试
echo ==========================================
echo.
echo 正在检查 Python ... OK (%PY%)
echo.
echo 提示：如果同学的电脑连不上，请右键本文件
echo      选择"以管理员身份运行"以放行防火墙。
echo.

rem 防火墙规则由 lan_test.py 自动添加，这里再尝试一次（管理员权限下生效）
netsh advfirewall firewall add rule name="ChatRoom_LAN_TCP_8888" dir=in action=allow protocol=TCP localport=8888 >nul 2>&1
netsh advfirewall firewall add rule name="ChatRoom_LAN_WEB_8080" dir=in action=allow protocol=TCP localport=8080 >nul 2>&1

%PY% lan_test.py
goto DONE

:NOPYTHON
echo [错误] 没有找到 Python。
echo 请安装 Python 3.8 以上版本，安装时勾选 "Add Python to PATH"。
echo 下载地址：https://www.python.org/downloads/

:DONE
echo.
pause
