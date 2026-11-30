
import argparse
import base64
import os
import socket
import sys
import threading

from protocol import CHUNK_SIZE, MAX_FILE_SIZE, MessageReader, encode

target = "all"
username = ""
sock = None
stop = threading.Event()
current_tid = None
tid_event = threading.Event()


def receive_loop(reader):
    global current_tid
    while not stop.is_set():
        try:
            msg = reader.read_message()
        except (OSError, ValueError):
            break
        if msg is None:
            print("\n[系统] 与服务器断开连接")
            stop.set()
            break
        mtype = msg.get("type")
        if mtype == "login_ok":
            print(f"[系统] 登录成功，当前在线: {', '.join(msg.get('users', []))}")
        elif mtype == "login_fail":
            print(f"[系统] 登录失败: {msg.get('reason')}")
        elif mtype == "msg":
            who = msg.get("sender")
            tag = "私聊" if msg.get("private") else "群聊"
            print(f"\n[{msg.get('time')}][{tag}] {who}: {msg.get('content')}")
        elif mtype == "notice":
            print(f"\n[系统] {msg.get('content')}")
        elif mtype == "user_list":
            print(f"[在线 {msg.get('count')} 人] {', '.join(msg.get('users', []))}")
        elif mtype == "file_start_ack":
            current_tid = msg.get("transfer_id")
            tid_event.set()
        elif mtype == "file_offer":
            print(f"\n[文件] {msg.get('sender')} 发来文件「{msg.get('filename')}」"
                  f" ({msg.get('size')} B)，id={msg.get('transfer_id')}")
        elif mtype == "file_chunk":
            pass
        elif mtype == "file_end":
            print(f"[文件] 传输完成: {msg.get('filename')}（命令行版不落盘，Web 版会自动下载）")
        elif mtype == "error":
            print(f"\n[错误] {msg.get('content')}")
        elif mtype == "disconnected":
            print("\n[系统] 连接已断开")
    sys.stdout.flush()


def send_file(path):
    global target
    if not os.path.isfile(path):
        print("[错误] 文件不存在")
        return
    size = os.path.getsize(path)
    if size > MAX_FILE_SIZE:
        print(f"[错误] 文件超过 {MAX_FILE_SIZE // 1024 // 1024}MB 上限")
        return
    filename = os.path.basename(path)
    tid_event.clear()
    sock.sendall(encode({"type": "file_start", "filename": filename, "size": size, "target": target}))
    if not tid_event.wait(timeout=3):
        print("[错误] 未收到服务端文件回执")
        return
    tid = current_tid
    with open(path, "rb") as f:
        index = 0
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            sock.sendall(encode({
                "type": "file_chunk", "transfer_id": tid,
                "index": index, "data": base64.b64encode(chunk).decode("ascii")
            }))
            index += 1
    sock.sendall(encode({"type": "file_end", "transfer_id": tid}))
    print(f"[文件] 已发送 {filename} ({size} B)")


def main():
    global sock, username, target
    parser = argparse.ArgumentParser(description="多线程 TCP 聊天室 - 命令行客户端")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8888)
    parser.add_argument("--user", required=True, help="你的用户名")
    args = parser.parse_args()

    sock = socket.create_connection((args.host, args.port), timeout=5)
    sock.settimeout(None)
    username = args.user
    reader = MessageReader(sock)
    sock.sendall(encode({"type": "login", "username": username}))

    t = threading.Thread(target=receive_loop, args=(reader,), daemon=True)
    t.start()

    print("命令: /w 张三 你好 | /all | /file 路径 | /users | /quit")
    try:
        while not stop.is_set():
            line = input(">> ").strip()
            if not line:
                continue
            if line == "/quit":
                break
            if line == "/all":
                target = "all"
                print("[系统] 已切换到群聊")
            elif line == "/users":
                sock.sendall(encode({"type": "ping"}))
            elif line.startswith("/w "):
                parts = line[3:].split(" ", 1)
                if len(parts) == 2:
                    target = parts[0]
                    print(f"[系统] 私聊目标: {target}")
                    sock.sendall(encode({"type": "msg", "content": parts[1], "target": target}))
                else:
                    print("[错误] 格式: /w 用户名 内容")
            elif line.startswith("/file "):
                send_file(line[6:].strip())
            else:
                sock.sendall(encode({"type": "msg", "content": line, "target": target}))
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        stop.set()
        try:
            sock.sendall(encode({"type": "logout"}))
        except OSError:
            pass
        sock.close()


if __name__ == "__main__":
    main()
