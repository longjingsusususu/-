
import argparse
import base64
import datetime
import http.server
import json
import os
import queue
import re
import socket
import threading
import time
import uuid
from email.parser import BytesParser
from email.policy import default as email_policy
from urllib.parse import parse_qs, unquote, urlparse

from protocol import CHUNK_SIZE, MAX_FILE_SIZE, MessageReader, encode

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def safe_name(name):
    """去掉路径分隔符和危险字符，防止目录穿越"""
    name = os.path.basename(str(name)).strip() or "文件"
    return re.sub(r'[^\w.\-\u4e00-\u9fff]', '_', name)[:120]


class Session:
    """一个浏览器标签页对应的 TCP 会话"""

    def __init__(self, host, port, username, download_dir, connector=None):
        self.token = uuid.uuid4().hex
        self.host = host
        self.port = port
        self.connector = connector
        self.username = username
        self.download_dir = download_dir
        self.q = queue.Queue()
        self.sock = None
        self.reader = None
        self.connected = False
        self.stop = threading.Event()
        self.send_lock = threading.Lock()
        self.users = []
        self.files = {}
        self.thread = None
        self.ack_event = threading.Event()
        self.last_ack = None
        self.history_event = threading.Event()
        self.last_history = None


    def connect(self):
        """建立 TCP 连接并完成登录，返回 (是否成功, 说明)"""
        try:
            if self.connector:
                sock = self.connector()
            else:
                sock = socket.create_connection((self.host, self.port), timeout=5)
            sock.settimeout(None)
            sock.sendall(encode({"type": "login", "username": self.username}))
            reader = MessageReader(sock)
            reply = reader.read_message()
            if not reply or reply.get("type") != "login_ok":
                reason = reply.get("reason", "登录失败") if reply else "服务端无响应"
                sock.close()
                return False, reason
            with self.send_lock:
                self.sock = sock
                self.reader = reader
                self.users = reply.get("users", [])
                self.connected = True
            self.q.put(reply)
            return True, "ok"
        except (OSError, ValueError) as exc:
            return False, str(exc)

    def start(self):
        self.thread = threading.Thread(target=self._receive_loop, daemon=True,
                                       name=f"session-{self.username}")
        self.thread.start()

    def send(self, msg):
        with self.send_lock:
            if not self.connected or not self.sock:
                return False
            try:
                self.sock.sendall(encode(msg))
                return True
            except OSError:
                return False

    def close(self):
        self.stop.set()
        self.connected = False
        with self.send_lock:
            if self.sock:
                try:
                    self.sock.sendall(encode({"type": "logout"}))
                except OSError:
                    pass
                try:
                    self.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    self.sock.close()
                except OSError:
                    pass
            self.sock = None
        for info in self.files.values():
            if info.get("fh") and not info["fh"].closed:
                info["fh"].close()
            try:
                if info.get("path") and os.path.exists(info["path"]):
                    os.remove(info["path"])
            except OSError:
                pass

    def _receive_loop(self):
        while not self.stop.is_set():
            with self.send_lock:
                reader = self.reader
            if reader is None:
                time.sleep(0.3)
                continue
            try:
                msg = reader.read_message()
            except (OSError, ValueError):
                msg = None

            if msg is None:
                self.connected = False
                with self.send_lock:
                    self.sock = None
                    self.reader = None
                self.q.put({"type": "disconnected", "content": "与服务器断开连接，正在重连..."})
                self._reconnect()
                continue

            mtype = msg.get("type")
            if mtype == "file_start_ack":
                self.last_ack = msg
                self.ack_event.set()
            elif mtype == "history_list":
                self.last_history = msg
                self.history_event.set()
            if mtype == "user_list":
                self.users = msg.get("users", [])
            elif mtype == "file_offer":
                self._prepare_download(msg)
            elif mtype == "file_chunk":
                self._write_chunk(msg)
            elif mtype == "file_end":
                self._finish_download(msg)
            elif mtype == "file_cancel":
                self._cancel_download(msg)
            self.q.put(msg)

    def _reconnect(self):
        """每 2 秒尝试重连，直到成功或会话关闭"""
        while not self.stop.is_set():
            time.sleep(2)
            ok, reason = self.connect()
            if ok:
                self.q.put({"type": "reconnected", "content": "已重新连接服务器", "time": ""})
                return


    def _prepare_download(self, msg):
        tid = msg.get("transfer_id")
        if not tid or tid in self.files:
            return
        os.makedirs(self.download_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%m%d_%H%M%S")
        filename = safe_name(msg.get("filename"))
        saved = f"{stamp}_{self.username}_{filename}"
        path = os.path.join(self.download_dir, saved)
        try:
            fh = open(path, "wb")
            self.files[tid] = {"path": path, "saved": saved, "filename": filename,
                               "size": 0, "fh": fh}
        except OSError:
            pass

    def _write_chunk(self, msg):
        info = self.files.get(msg.get("transfer_id"))
        if not info or not info.get("fh") or info["fh"].closed:
            return
        try:
            data = base64.b64decode(msg.get("data", ""))
            info["fh"].write(data)
            info["size"] += len(data)
        except Exception:
            pass

    def _finish_download(self, msg):
        tid = msg.get("transfer_id")
        info = self.files.pop(tid, None)
        if not info:
            return
        try:
            info["fh"].close()
        except OSError:
            pass
        push = dict(msg)
        push["type"] = "file_ready"
        push["url"] = "/download/" + info["saved"]
        push["saved_as"] = info["saved"]
        self.q.put(push)

    def _cancel_download(self, msg):
        info = self.files.pop(msg.get("transfer_id"), None)
        if not info:
            return
        try:
            info["fh"].close()
            os.remove(info["path"])
        except OSError:
            pass


class BridgeHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ChatBridge/1.0"

    # ---------- 基础响应工具 ----------
    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, content_type):
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            self._json({"ok": False, "error": "文件不存在"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if content_type.startswith("application/"):
            self.send_header("Content-Disposition",
                             'attachment; filename*=UTF-8\'\'' + os.path.basename(path))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        return self.rfile.read(length) if length else b""

    def _session(self):
        parsed = urlparse(self.path)
        token = parse_qs(parsed.query).get("token", [None])[0]
        if not token:
            return None
        with self.server.lock:
            return self.server.sessions.get(token)

    def _auth(self):
        s = self._session()
        if not s:
            self._json({"ok": False, "error": "会话不存在，请重新登录"}, 401)
        return s

    def log_message(self, fmt, *args):

        if len(args) > 1 and (str(args[1]).startswith("4") or str(args[1]).startswith("5")):
            super().log_message(fmt, *args)


    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/config":

            self._json({"ok": True,
                        "chat_host": self.server.chat_host,
                        "chat_port": self.server.chat_port,
                        "force_config": self.server.force_config})
            return
        if path == "/api/events":
            self._sse()
            return
        if path == "/api/state":
            s = self._auth()
            if not s:
                return
            self._json({"ok": True, "username": s.username, "connected": s.connected,
                        "users": s.users})
            return
        if path == "/api/history":
            s = self._auth()
            if not s:
                return
            query = parse_qs(parsed.query)
            scope = query.get("scope", ["all"])[0]
            peer = (query.get("peer", [None])[0] or "").strip() or None
            try:
                limit = int(query.get("limit", ["30"])[0])
            except (TypeError, ValueError):
                limit = 30
            s.history_event.clear()
            ok = s.send({"type": "history", "scope": scope, "limit": limit, "peer": peer})
            if not ok or not s.history_event.wait(timeout=5):
                self._json({"ok": False, "error": "查询历史消息超时"})
                return
            data = s.last_history or {}
            self._json({"ok": True, "scope": data.get("scope", scope),
                        "peer": data.get("peer"),
                        "messages": data.get("messages", [])})
            return
        if path.startswith("/download/"):
            name = safe_name(unquote(path[len("/download/"):]))
            self._file(os.path.join(self.server.download_dir, name), "application/octet-stream")
            return

        static_map = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/index.html": ("index.html", "text/html; charset=utf-8"),
            "/style.css": ("style.css", "text/css; charset=utf-8"),
            "/app.js": ("app.js", "application/javascript; charset=utf-8"),
        }
        if path in static_map:
            filename, ctype = static_map[path]
            self._file(os.path.join(self.server.static_dir, filename), ctype)
            return
        self._json({"ok": False, "error": "Not Found"}, 404)

    def _sse(self):
        s = self._auth()
        if not s:
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        try:
            while not s.stop.is_set():
                try:
                    msg = s.q.get(timeout=3)
                except queue.Empty:
                    try:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                    except (OSError, ConnectionError):
                        break
                    continue
                try:
                    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
                    self.wfile.write(b"data: " + data + b"\n\n")
                    self.wfile.flush()
                except (OSError, ConnectionError):
                    break
        except (OSError, ConnectionError):
            pass


    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/login":
            body = self._body()
            try:
                data = json.loads(body.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._json({"ok": False, "error": "请求格式错误"}, 400)
                return
            host = str(data.get("host") or "127.0.0.1").strip()
            try:
                port = int(data.get("port") or 8888)
            except (TypeError, ValueError):
                port = 8888
            username = str(data.get("username") or "").strip()
            if not username:
                self._json({"ok": False, "error": "请输入昵称"})
                return
            s = Session(host, port, username, self.server.download_dir,
                        getattr(self.server, "connector", None))
            ok, reason = s.connect()
            if not ok:
                self._json({"ok": False, "error": reason})
                return
            with self.server.lock:
                self.server.sessions[s.token] = s
            s.start()
            self._json({"ok": True, "token": s.token, "username": username})
            return

        s = self._auth()
        if not s:
            return

        if path == "/api/send":
            data = json.loads(self._body().decode("utf-8") or "{}")
            content = str(data.get("content", ""))
            target = data.get("target", "all")
            if not content.strip():
                self._json({"ok": False, "error": "消息不能为空"})
                return
            ok = s.send({"type": "msg", "content": content[:2000], "target": target})
            self._json({"ok": ok, "error": None if ok else "连接已断开"})
            return

        if path == "/api/upload":
            self._upload(s)
            return

        if path == "/api/logout":
            with self.server.lock:
                self.server.sessions.pop(s.token, None)
            s.close()
            self._json({"ok": True})
            return

        self._json({"ok": False, "error": "Not Found"}, 404)

    def _upload(self, session):
        """解析 multipart/form-data，把文件按 CHUNK_SIZE 分片通过 TCP 发出"""
        raw = self._body()
        ctype = self.headers.get("Content-Type", "")
        m = re.search(r'boundary=(?:"([^"]+)"|([^;]+))', ctype)
        if not m:
            self._json({"ok": False, "error": "缺少 multipart boundary"}, 400)
            return
        boundary = (m.group(1) or m.group(2)).strip()
        try:
            mail = BytesParser(policy=email_policy).parsebytes(
                ("Content-Type: multipart/form-data; boundary=\"" + boundary + "\"\r\n"
                 "MIME-Version: 1.0\r\n\r\n").encode("ascii") + raw)
            file_data = None
            filename = None
            target = "all"
            for part in mail.iter_parts():
                disp = part.get("Content-Disposition", "")
                nm = re.search(r'name="([^"]*)"', disp)
                name = nm.group(1) if nm else ""
                payload = part.get_payload(decode=True) or b""
                if name == "file":
                    file_data = payload
                    filename = part.get_filename() or "文件"
                elif name == "target":
                    target = payload.decode("utf-8", "ignore").strip() or "all"
        except Exception as exc:
            self._json({"ok": False, "error": f"解析上传失败: {exc}"}, 400)
            return

        if file_data is None:
            self._json({"ok": False, "error": "没有收到文件"})
            return
        if not (0 < len(file_data) <= MAX_FILE_SIZE):
            self._json({"ok": False, "error": f"文件大小需在 1B ~ {MAX_FILE_SIZE // 1024 // 1024}MB"})
            return

        filename = safe_name(filename)

        session.ack_event.clear()
        ok = session.send({"type": "file_start", "filename": filename,
                           "size": len(file_data), "target": target})
        if not ok or not session.ack_event.wait(timeout=3):
            self._json({"ok": False, "error": "未收到文件传输回执"})
            return
        tid = (session.last_ack or {}).get("transfer_id")
        if not tid:
            self._json({"ok": False, "error": "文件传输编号无效"})
            return

        total = 0
        for i in range(0, len(file_data), CHUNK_SIZE):
            chunk = file_data[i:i + CHUNK_SIZE]
            if not session.send({"type": "file_chunk", "transfer_id": tid, "index": i // CHUNK_SIZE,
                                 "data": base64.b64encode(chunk).decode("ascii")}):
                self._json({"ok": False, "error": "传输中断"})
                return
            total += len(chunk)
        session.send({"type": "file_end", "transfer_id": tid})
        self._json({"ok": True, "filename": filename, "size": total, "target": target})


class ChatWebBridge(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, host, port, static_dir, download_dir,
                 chat_host="127.0.0.1", chat_port=8888, force_config=False,
                 connector=None):
        self.static_dir = static_dir
        self.download_dir = download_dir
        self.chat_host = chat_host
        self.chat_port = chat_port

        self.connector = connector
       
        self.force_config = force_config
        self.sessions = {}
        self.lock = threading.Lock()
        os.makedirs(download_dir, exist_ok=True)
        super().__init__((host, port), BridgeHandler)


def free_port(host, preferred):
    """端口被占用时自动返回一个空闲端口，避免 WinError 10013/10048。"""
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
    parser = argparse.ArgumentParser(description="聊天室 Web 图形客户端网桥")
    parser.add_argument("--host", default="127.0.0.1", help="网页监听地址")
    parser.add_argument("--port", type=int, default=8080, help="网页端口")
    parser.add_argument("--chat-host", default="127.0.0.1", help="聊天服务端地址")
    parser.add_argument("--chat-port", type=int, default=8888, help="聊天服务端端口")
    parser.add_argument("--download-dir", default=os.path.join(BASE_DIR, "downloads"))
    args = parser.parse_args()
    port = free_port(args.host, args.port)

    bridge = ChatWebBridge(args.host, port,
                           os.path.join(BASE_DIR, "static"), args.download_dir,
                           args.chat_host, args.chat_port)
    print("=" * 46)
    print(" 浏览器客户端已启动")
    if port != args.port:
        print(f" [提示] 端口 {args.port} 被占用，已自动改用 {port}")
    print(f" 打开 http://{args.host}:{port}")
    print(f" 连接聊天服务端 {args.chat_host}:{args.chat_port}")
    print(f" 接收的文件保存到 {os.path.abspath(args.download_dir)}")
    print(" Ctrl+C 停止")
    print("=" * 46)
    try:
        bridge.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭网页客户端...")
    finally:
        with bridge.lock:
            for s in list(bridge.sessions.values()):
                s.close()
        bridge.shutdown()
        bridge.server_close()


if __name__ == "__main__":
    main()
