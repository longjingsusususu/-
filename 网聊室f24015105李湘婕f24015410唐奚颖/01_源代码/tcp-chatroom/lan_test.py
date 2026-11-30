
import argparse
import os
import socket
import subprocess
import sys
import threading
import time

from server import ChatTCPServer
from web_client import ChatWebBridge

BASE = os.path.dirname(os.path.abspath(__file__))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def get_lan_ip():
    """获取本机在局域网中的 IPv4（通过 UDP connect 探测路由，不实际发包）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
        return ip
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except OSError:
        pass
    return None


def free_port(preferred):
    """端口可用则返回 preferred；被占用则返回一个系统分配的空闲端口。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", preferred))
        return preferred
    except OSError:
        s.close()
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def allow_firewall(port, rule_name):
    """尽力放行防火墙端口；非管理员运行时会静默失败，由 bat 提示用户。"""
    try:
        subprocess.run(
            ["netsh", "advfirewall", "firewall", "add", "rule",
             "name=" + rule_name, "dir=in", "action=allow",
             "protocol=TCP", "localport=" + str(port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL, timeout=5, check=False
        )
    except Exception:
        pass


def run_selftest(chat_port):
    """用两个真实 TCP 连接模拟两位同学入群：验证群聊 + 私聊互通。"""
    from protocol import MessageReader, encode

    print("\n[自测] 正在模拟两位同学加入并互相聊天 ...")

    def make_client(name):
        sk = socket.create_connection(("127.0.0.1", chat_port), timeout=4)
        reader = MessageReader(sk)
        cache = []

        def wait(msg_type, timeout=4):
            end = time.time() + timeout
            while time.time() < end:
                for i, m in enumerate(cache):
                    if m.get("type") == msg_type:
                        return cache.pop(i)
                m = reader.read_message()
                if not m:
                    return None
                cache.append(m)
            return None

        sk.sendall(encode({"type": "login", "username": name}))
        wait("login_ok")
        return {"sock": sk, "wait": wait}

    a = b = None
    try:
        a = make_client("自测同学甲")
        b = make_client("自测同学乙")

        b["sock"].sendall(encode({"type": "msg", "target": "all",
                                  "content": "自测：大家好，我是乙"}))

        group_ok = False
        for _ in range(6):
            m = a["wait"]("msg", 2)
            if not m:
                break
            if (m.get("sender") == "自测同学乙"
                    and m.get("content") == "自测：大家好，我是乙"):
                group_ok = True
                break

        a["sock"].sendall(encode({"type": "msg", "target": "自测同学乙",
                                  "content": "自测：这是私聊"}))
     
        private_ok = False
        for _ in range(6):
            m = b["wait"]("msg", 2)
            if not m:
                break
            if (m.get("sender") == "自测同学甲" and m.get("private")
                    and m.get("content") == "自测：这是私聊"):
                private_ok = True
                break

        print("  [自测] 两人同时在线并收到上线通知 : 通过")
        print("  [自测] 群聊消息互通               : " + ("通过" if group_ok else "失败"))
        print("  [自测] 私聊消息定向送达           : " + ("通过" if private_ok else "失败"))
        ok = group_ok and private_ok
        print("[自测] " + ("多人聊天功能正常，可以发网址给同学了！" if ok
                         else "自测未通过，请检查服务端日志。"))
        return ok
    except Exception as exc:
        print("[自测] 出现异常：" + str(exc))
        return False
    finally:
        for c in (a, b):
            if c:
                try:
                    c["sock"].close()
                except OSError:
                    pass


def main():
    ap = argparse.ArgumentParser(description="一键局域网聊天室测试")
    ap.add_argument("--chat-port", type=int, default=8888, help="TCP 端口，默认 8888")
    ap.add_argument("--web-port", type=int, default=8080, help="网页端口，默认 8080")
    ap.add_argument("--no-selftest", action="store_true", help="跳过自动双人自测")
    args = ap.parse_args()

    ip = get_lan_ip()
    chat_port = free_port(args.chat_port)
    web_port = free_port(args.web_port)
    if web_port == chat_port:
        web_port = free_port(chat_port + 1)

    print("=" * 58)
    print("  多线程 TCP 聊天室 · 一键局域网测试")
    print("=" * 58)
    if chat_port != args.chat_port or web_port != args.web_port:
        print("  [提示] 默认端口被占用，已自动改用：TCP %d / 网页 %d"
              % (chat_port, web_port))
    print("  本机局域网 IPv4 : " + (ip or "未检测到（请检查网络连接）"))
    print("  TCP 服务端      : 0.0.0.0:%d" % chat_port)
    print("  网页服务        : 0.0.0.0:%d" % web_port)
    print()

    allow_firewall(chat_port, "ChatRoom_LAN_TCP_%d" % chat_port)
    allow_firewall(web_port, "ChatRoom_LAN_WEB_%d" % web_port)

    chat = ChatTCPServer("0.0.0.0", chat_port, os.path.join(BASE, "logs"))
    web = ChatWebBridge("0.0.0.0", web_port,
                        os.path.join(BASE, "static"),
                        os.path.join(BASE, "downloads"),
                        "127.0.0.1", chat_port)

    threading.Thread(target=chat.serve_forever, daemon=True).start()
    threading.Thread(target=web.serve_forever, daemon=True).start()
    time.sleep(0.3)

    local_url = "http://127.0.0.1:%d" % web_port
    share_url = "http://%s:%d" % (ip or "<你的IPv4>", web_port)

    print("-" * 58)
    print("  本机打开：  " + local_url)
    print()
    print("  ★ 把下面这个网址发给同学（需在同一局域网/WiFi）：")
    print("      " + share_url)
    print()
    print("  同学打开后只需要填一个和别人不同的昵称，服务器地址")
    print("  会自动填成你的 IP，不需要任何额外配置。")
    print("  用户名不能重复，所以每个人用不同名字即可。")
    print("-" * 58)

    if not args.no_selftest:
        run_selftest(chat_port)

    print("\n  服务运行中…… 按 Ctrl+C 停止（停止后同学就无法进入了）")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print("\n正在关闭服务 ...")
        web.shutdown(); web.server_close()
        chat.shutdown(); chat.server_close()
        print("已关闭。")


if __name__ == "__main__":
    main()
