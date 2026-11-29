
import argparse
import os
import socket
import threading
import time
import webbrowser

from server import ChatTCPServer
from web_client import ChatWebBridge

BASE = os.path.dirname(os.path.abspath(__file__))


def free_port(host, preferred):
    """端口可用则返回 preferred；被占用则返回系统分配的空闲端口。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((host, preferred))
        return preferred
    except OSError:
        s.close()
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind((host, 0))
        return s.getsockname()[1]
    finally:
        s.close()


def main():
    p = argparse.ArgumentParser(description="一键启动聊天室演示")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--chat-port", type=int, default=8888)
    p.add_argument("--web-port", type=int, default=8080)
    args = p.parse_args()

    chat_port = free_port(args.host, args.chat_port)
    web_port = free_port(args.host, args.web_port)
    if web_port == chat_port:
        web_port = free_port(args.host, chat_port + 1)

    chat = ChatTCPServer(args.host, chat_port, os.path.join(BASE, "logs"))
  
    chat_host_for_page = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    web = ChatWebBridge(args.host, web_port,
                        os.path.join(BASE, "static"),
                        os.path.join(BASE, "downloads"),
                        chat_host_for_page, chat_port)

    threading.Thread(target=chat.serve_forever, daemon=True).start()
    threading.Thread(target=web.serve_forever, daemon=True).start()

    url = ("http://127.0.0.1:%d" % web_port) if args.host in ("0.0.0.0", "::") \
        else ("http://%s:%d" % (args.host, web_port))
    print("=" * 54)
    print(" 聊天室演示已启动（同一进程内两个服务）")
    if chat_port != args.chat_port or web_port != args.web_port:
        print(" [提示] 默认端口被占用，已自动改用：TCP %d / 网页 %d"
              % (chat_port, web_port))
    print(" 本机网页地址: " + url)
    if args.host in ("0.0.0.0", "::"):
        print(" 局域网同学访问: http://<本机IPv4>:%d" % web_port)
    print(" TCP 端口: %d" % chat_port)
    print(" 可再开几个浏览器标签页，用不同昵称登录来演示多人聊天")
    print(" Ctrl+C 退出")
    print("=" * 54)
    time.sleep(0.5)
    webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        web.shutdown(); web.server_close()
        chat.shutdown(); chat.server_close()
        print("已关闭。")


if __name__ == "__main__":
    main()
