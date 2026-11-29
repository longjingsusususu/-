
import argparse
import datetime
import logging
import os
import re
import socket
import socketserver
import threading
import uuid

from protocol import (
    MAX_FILE_SIZE, MessageReader, b64decode, encode, now
)
from db import ChatDB
from ai_assistant import AI_NAME, is_mention, reply as ai_reply


class Client:
    """一个已登录的客户端连接"""

    def __init__(self, sock, addr, username):
        self.sock = sock
        self.addr = addr
        self.username = username
        self.send_lock = threading.Lock()
        self.alive = True

    def send(self, msg: dict):
        if not self.alive:
            return False
        try:
            with self.send_lock:
                self.sock.sendall(encode(msg))
            return True
        except OSError:
            self.alive = False
            return False

    def close(self):
        self.alive = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class ChatState:
    """所有连接共享的状态，用 RLock 保护"""

    def __init__(self, log_dir="logs", db_path=None):
        self.clients = {}
        self.lock = threading.RLock()
        self.logger = self._make_logger(log_dir)

        db_path = db_path or os.path.join(os.path.dirname(os.path.abspath(log_dir)),
                                          "chat_data", "chat.db")
        self.db = ChatDB(db_path)
        self.log(f"数据库已就绪: {self.db.db_path}")

    @staticmethod
    def _make_logger(log_dir):
        os.makedirs(log_dir, exist_ok=True)
        today = datetime.date.today().isoformat()
        logger = logging.getLogger("chat_server")
        logger.setLevel(logging.INFO)
        logger.handlers.clear()
        fh = logging.FileHandler(os.path.join(log_dir, f"chat_{today}.log"), encoding="utf-8")
        fh.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
        logger.addHandler(fh)
        return logger

    def log(self, text):
        self.logger.info(text)

    def names(self):

        with self.lock:
            return sorted(set(self.clients.keys()) | {AI_NAME})

    def add(self, client):
        with self.lock:
            if client.username in self.clients:
                return False
            self.clients[client.username] = client
            return True

    def remove(self, username):
        with self.lock:
            self.clients.pop(username, None)

    def get(self, username):
        with self.lock:
            return self.clients.get(username)

    def broadcast(self, msg, exclude=None):
        """群发；exclude 为不需要接收的用户名"""
        with self.lock:
            targets = [c for name, c in self.clients.items() if name != exclude]
        for c in targets:
            c.send(msg)

    def send_user_list(self):
        names = self.names()
        self.broadcast({"type": "user_list", "users": names, "count": len(names)})


class ChatHandler(socketserver.BaseRequestHandler):
    """每个客户端连接对应一个 ChatHandler 实例，运行在一个独立线程里"""

    def handle(self):
        state = self.server.chat

        try:
            self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        reader = MessageReader(self.request)
        client = None
        username = None
        self.transfers = {}
        self.addr_text = f"{self.client_address[0]}:{self.client_address[1]}"

        try:

            first = reader.read_message()
            if not first or first.get("type") != "login":
                self.request.sendall(encode({"type": "error", "content": "请先发送登录请求"}))
                return

            username = str(first.get("username", "")).strip()
            if not (1 <= len(username) <= 20) or re.search(r"[\n\r\t]", username):
                self._send_raw({"type": "login_fail", "reason": "用户名需为 1-20 个字符且不含空白控制符"})
                return
            if username == AI_NAME:
                self._send_raw({"type": "login_fail", "reason": "该昵称是系统保留的 AI 助手"})
                return

            client = Client(self.request, self.client_address, username)
            if not state.add(client):
                self._send_raw({"type": "login_fail", "reason": f"用户名「{username}」已被占用"})
                return

            state.db.record_login(username, self.addr_text)
            state.log(f"{username} ({self.addr_text}) 上线")
            client.send({"type": "login_ok", "username": username, "users": state.names()})
            state.broadcast({"type": "notice", "content": f"{username} 加入了聊天室", "time": now()})
            state.send_user_list()


            while True:
                msg = reader.read_message()
                if msg is None:
                    break
                mtype = msg.get("type")

                if mtype == "msg":
                    self._handle_msg(state, username, msg)
                elif mtype == "file_start":
                    self._handle_file_start(state, username, msg)
                elif mtype == "file_chunk":
                    self._handle_file_chunk(state, username, msg)
                elif mtype == "file_end":
                    self._handle_file_end(state, username, msg)
                elif mtype == "ping":
                    client.send({"type": "pong", "time": now()})
                elif mtype == "history":
                    scope = msg.get("scope", "all")
                    try:
                        limit = int(msg.get("limit", 30))
                    except (TypeError, ValueError):
                        limit = 30
                    peer = str(msg.get("peer", "")).strip() or None
                    messages = state.db.history(limit, scope, username, peer)
                    client.send({"type": "history_list", "scope": scope,
                                 "peer": peer, "messages": messages, "time": now()})
                elif mtype == "stats":
                    client.send({"type": "stats", **state.db.stats()})
                elif mtype == "logout":
                    break
                else:
                    client.send({"type": "error", "content": f"未知消息类型: {mtype}"})

        except (OSError, ConnectionError, ValueError) as exc:
            state.log(f"{username or self.addr_text} 连接异常: {exc}")
        finally:

            if username:
                for tid, info in list(self.transfers.items()):
                    for target in info["recipients"]:
                        if target:
                            target.send({"type": "file_cancel", "transfer_id": tid, "reason": "发送方断开连接"})
                state.remove(username)
                state.log(f"{username} ({self.addr_text}) 下线")
                state.broadcast({"type": "notice", "content": f"{username} 离开了聊天室", "time": now()})
                state.send_user_list()
            if client:
                client.close()

    def _send_raw(self, msg):
        try:
            self.request.sendall(encode(msg))
        except OSError:
            pass

    def _resolve_targets(self, state, username, target):
        """返回接收者 Client 列表；target='all' 表示所有在线用户（含发送者）"""
        if target == "all" or not target:
            with state.lock:
                return list(state.clients.values())
        target = str(target)

        c = state.get(target)
        if c is None:
            sender = state.get(username)
            if sender:
                sender.send({"type": "error", "content": f"用户「{target}」不在线"})
            return []
        return [c]

    def _handle_msg(self, state, username, msg):
        content = str(msg.get("content", ""))
        if not content.strip():
            return
        if len(content) > 2000:
            content = content[:2000]
        target = msg.get("target", "all")
        private = target != "all" and bool(target)

        out = {
            "type": "msg", "sender": username, "target": target,
            "content": content, "private": private, "time": now()
        }


        if target == AI_NAME:
            sender = state.get(username)
            if sender:
                sender.send(out)
            state.db.save_message(username, target, True, content)
            answer = ai_reply(content, username)
            state.db.save_message(AI_NAME, username, True, answer)
            if sender:
                sender.send({"type": "msg", "sender": AI_NAME, "target": username,
                             "content": answer, "private": True, "time": now()})
            state.log(f"{username} 私聊 AI助手: {content[:60]}")
            return

        receivers = self._resolve_targets(state, username, target)
        delivered = set()
        for c in receivers:
            c.send(out)
            delivered.add(c.username)
        if private:
            sender = state.get(username)
            if sender and sender.username not in delivered:
                sender.send(out)
        state.db.save_message(username, target, private, content)
        state.log(f"{username} -> {target}: {content[:80]}")


        if not private and is_mention(content):
            answer = ai_reply(content, username)
            state.db.save_message(AI_NAME, "all", False, answer)
            state.broadcast({"type": "msg", "sender": AI_NAME, "target": "all",
                             "content": answer, "private": False, "time": now()})
            state.log(f"AI助手 在群聊回复 {username}: {answer[:60]}")

    def _handle_file_start(self, state, username, msg):
        filename = os.path.basename(str(msg.get("filename", "文件"))).strip() or "文件"
        try:
            size = int(msg.get("size", 0))
        except (TypeError, ValueError):
            size = 0
        target = msg.get("target", "all")
        if size <= 0 or size > MAX_FILE_SIZE:
            state.get(username) and state.get(username).send(
                {"type": "error", "content": f"文件大小需在 1B ~ {MAX_FILE_SIZE // 1024 // 1024}MB 之间"})
            return

        receivers = self._resolve_targets(state, username, target)

        if target == "all" or not target:
            receivers = [c for c in receivers if c.username != username]
        if not receivers and target != "all":
            return
        tid = uuid.uuid4().hex[:8]
        self.transfers[tid] = {
            "sender": username, "filename": filename, "size": size,
            "target": target, "recipients": receivers, "received": 0
        }
   
        sender_client = state.get(username)
        if sender_client:
            sender_client.send({
                "type": "file_start_ack", "transfer_id": tid,
                "filename": filename, "size": size
            })
        offer = {
            "type": "file_offer", "transfer_id": tid, "sender": username,
            "filename": filename, "size": size, "target": target, "time": now()
        }
        for c in receivers:
            c.send(offer)
        state.log(f"{username} 发送文件 {filename} ({size} bytes) -> {target}, id={tid}")

    def _handle_file_chunk(self, state, username, msg):
        tid = msg.get("transfer_id")
        info = self.transfers.get(tid)
        if not info or info["sender"] != username:
            return
        try:
            raw = b64decode(msg.get("data", ""))
        except Exception:
            self._cancel_all(state, tid, "数据块解析失败")
            return
        info["received"] += len(raw)
        packet = {
            "type": "file_chunk", "transfer_id": tid,
            "index": msg.get("index", 0), "data": msg.get("data", "")
        }
        for c in info["recipients"]:
            c.send(packet)

    def _handle_file_end(self, state, username, msg):
        tid = msg.get("transfer_id")
        info = self.transfers.get(tid)
        if not info or info["sender"] != username:
            return
        end = {
            "type": "file_end", "transfer_id": tid, "sender": info["sender"],
            "filename": info["filename"], "size": info["received"], "time": now(),
            "target": info["target"],
            "private": bool(info["target"]) and info["target"] != "all"
        }
        for c in info["recipients"]:
            c.send(end)
        state.log(f"文件传输完成 id={tid}, 实际接收 {info['received']} bytes")
        self.transfers.pop(tid, None)

    def _cancel_all(self, state, tid, reason):
        info = self.transfers.pop(tid, None)
        if not info:
            return
        for name in info["recipients"]:
            c = state.get(name) if isinstance(name, str) else name
            if c:
                c.send({"type": "file_cancel", "transfer_id": tid, "reason": reason})


class ChatTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, host="0.0.0.0", port=8888, log_dir="logs", db_path=None):
        self.chat = ChatState(log_dir, db_path)
        super().__init__((host, port), ChatHandler)


def main():
    parser = argparse.ArgumentParser(description="多线程 TCP 聊天室服务端")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址，默认 0.0.0.0")
    parser.add_argument("--port", type=int, default=8888, help="监听端口，默认 8888")
    parser.add_argument("--log-dir", default="logs", help="日志目录")
    parser.add_argument("--db-path", default=None, help="SQLite 数据库路径")
    args = parser.parse_args()

    server = ChatTCPServer(args.host, args.port, args.log_dir, args.db_path)
    print("=" * 46)
    print(" 多线程 TCP 聊天室 · 服务端已启动")
    print(f" 监听地址: {args.host}:{args.port}")
    print(f" 日志目录: {os.path.abspath(args.log_dir)}")
    print(" Ctrl+C 停止")
    print("=" * 46)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务端...")
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
