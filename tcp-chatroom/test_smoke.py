
import base64
import http.client
import json
import os
import queue
import socket
import tempfile
import threading
import time
import unittest

from protocol import CHUNK_SIZE, MessageReader, encode
from server import ChatTCPServer
from web_client import ChatWebBridge

BASE = os.path.dirname(os.path.abspath(__file__))


class RawClient:
    """模拟一个真实 TCP 客户端"""

    def __init__(self, port, username):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.sock.settimeout(5)
        self.reader = MessageReader(self.sock)
        self.pending = []
        self.send({"type": "login", "username": username})

    def send(self, msg):
        self.sock.sendall(encode(msg))

    def next(self):
        if self.pending:
            return self.pending.pop(0)
        return self.reader.read_message()

    def wait_for(self, mtype, timeout=5, **cond):
        end = time.time() + timeout
        while time.time() < end:
            for i, cached in enumerate(self.pending):
                if cached.get("type") == mtype and all(
                        cached.get(k) == v for k, v in cond.items()):
                    return self.pending.pop(i)
            try:
                m = self.reader.read_message()
            except socket.timeout:
                continue
            if m is None:
                raise AssertionError("连接被关闭")
            self.pending.append(m)
        raise AssertionError(f"等待 {mtype} 超时，已收到: {[m.get('type') for m in self.pending]}")

    def close(self):
        self.sock.close()


def http_req(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body, headers=headers or {})
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    try:
        data = json.loads(raw.decode("utf-8")) if raw else None
    except ValueError:
        data = None
    return resp.status, data, raw


class SSEReader(threading.Thread):
    def __init__(self, port, token):
        super().__init__(daemon=True)
        self.events = queue.Queue()
        self.cache = []
        self.port = port
        self.token = token
        self.alive = True

    def run(self):
        try:
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
            conn.request("GET", "/api/events?token=" + self.token)
            resp = conn.getresponse()
            while self.alive:
                line = resp.fp.readline()
                if not line:
                    break
                if line.startswith(b"data: "):
                    self.events.put(json.loads(line[6:].decode("utf-8")))
        except Exception as exc:
            print("SSE DEBUG:", repr(exc))

    def wait_for(self, mtype, timeout=8, **cond):
        end = time.time() + timeout
        while time.time() < end:
            for i, cached in enumerate(self.cache):
                if cached.get("type") == mtype and all(
                        cached.get(k) == v for k, v in cond.items()):
                    return self.cache.pop(i)
            try:
                ev = self.events.get(timeout=0.2)
            except queue.Empty:
                continue
            self.cache.append(ev)
        raise AssertionError(f"SSE 等待 {mtype} 超时，已收到: {[e.get('type') for e in self.cache]}")


class SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chat_smoke_")
        cls.db_path = os.path.join(cls.tmp, "chat.db")
        cls.server = ChatTCPServer("127.0.0.1", 0, os.path.join(cls.tmp, "logs"), cls.db_path)
        cls.chat_port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

        cls.bridge = ChatWebBridge("127.0.0.1", 0,
                                   os.path.join(BASE, "static"),
                                   os.path.join(cls.tmp, "downloads"),
                                   "127.0.0.1", cls.chat_port)
        cls.web_port = cls.bridge.server_address[1]
        threading.Thread(target=cls.bridge.serve_forever, daemon=True).start()
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.bridge.shutdown(); cls.bridge.server_close()
        cls.server.shutdown(); cls.server.server_close()

    def test_01_login_group_private(self):
        alice = RawClient(self.chat_port, "alice")
        bob = RawClient(self.chat_port, "bob")
        self.assertEqual(alice.wait_for("login_ok")["username"], "alice")
        self.assertEqual(bob.wait_for("login_ok")["username"], "bob")
        alice.wait_for("user_list")
        bob.wait_for("user_list")

        alice.send({"type": "msg", "content": "大家早上好", "target": "all"})
        ga = alice.wait_for("msg", content="大家早上好")
        gb = bob.wait_for("msg", content="大家早上好")
        self.assertFalse(ga["private"])
        self.assertEqual(gb["sender"], "alice")

        alice.send({"type": "msg", "content": "这是悄悄话", "target": "bob"})
        pa = alice.wait_for("msg", content="这是悄悄话")
        pb = bob.wait_for("msg", content="这是悄悄话")
        self.assertTrue(pa["private"])
        self.assertTrue(pb["private"])
        self.assertEqual(pb["target"], "bob")

        notice = alice.wait_for("notice", content="bob 加入了聊天室")
        self.assertIn("bob", notice["content"])
        alice.close(); bob.close()

    def test_02_file_transfer(self):
        sender = RawClient(self.chat_port, "sender")
        recv = RawClient(self.chat_port, "receiver")
        sender.wait_for("login_ok"); recv.wait_for("login_ok")
        sender.wait_for("user_list"); recv.wait_for("user_list")

        payload = bytes(range(256)) * 40   # 10240 字节，跨多个分片
        sender.send({"type": "file_start", "filename": "测试文件.txt",
                     "size": len(payload), "target": "receiver"})
        ack = sender.wait_for("file_start_ack")
        tid = ack["transfer_id"]
        offer = recv.wait_for("file_offer", transfer_id=tid)
        self.assertEqual(offer["filename"], "测试文件.txt")

        for i in range(0, len(payload), CHUNK_SIZE):
            chunk = payload[i:i + CHUNK_SIZE]
            sender.send({"type": "file_chunk", "transfer_id": tid,
                         "index": i // CHUNK_SIZE,
                         "data": base64.b64encode(chunk).decode("ascii")})
        sender.send({"type": "file_end", "transfer_id": tid})

        got = b""
        expected = (len(payload) + CHUNK_SIZE - 1) // CHUNK_SIZE
        for _ in range(expected):
            got += base64.b64decode(recv.wait_for("file_chunk", transfer_id=tid)["data"])
        end = recv.wait_for("file_end", transfer_id=tid)
        self.assertEqual(got, payload)
        self.assertEqual(end["size"], len(payload))
        sender.close(); recv.close()

    def test_03_web_bridge(self):
        c = RawClient(self.chat_port, "webfriend")
        c.wait_for("login_ok"); c.wait_for("user_list")

        status, data, raw = http_req(self.web_port, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"login-screen", raw)

        status, data, _ = http_req(self.web_port, "GET", "/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(data["chat_port"], self.chat_port)

        status, data, _ = http_req(self.web_port, "POST", "/api/login",
                                   json.dumps({"username": "webber", "host": "127.0.0.1",
                                               "port": self.chat_port}).encode(),
                                   {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        token = data["token"]

        status, data, _ = http_req(self.web_port, "GET", "/api/state?token=" + token)
        self.assertEqual(status, 200)
        self.assertEqual(data["username"], "webber")

        sse = SSEReader(self.web_port, token)
        sse.start()
        time.sleep(0.3)

        status, data, _ = http_req(self.web_port, "POST", "/api/send?token=" + token,
                                   json.dumps({"content": "网页发来的消息", "target": "webfriend"}).encode(),
                                   {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        got = c.wait_for("msg", content="网页发来的消息")
        self.assertEqual(got["sender"], "webber")

        c.send({"type": "msg", "content": "网页能收到吗", "target": "webber"})
        ev = sse.wait_for("msg", content="网页能收到吗")
        self.assertEqual(ev["sender"], "webfriend")

        # 上传文件给 webfriend
        content = b"hello from web bridge\n" * 30
        boundary = "----smokeboundary"
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="target"\r\n\r\nwebfriend\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="web.txt"\r\n'
            f'Content-Type: text/plain\r\n\r\n'
        ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        status, data, _ = http_req(self.web_port, "POST", "/api/upload?token=" + token, body,
                                   {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"], data)
        offer = c.wait_for("file_offer")
        self.assertEqual(offer["filename"], "web.txt")
        received = b""
        for _ in range((len(content) + CHUNK_SIZE - 1) // CHUNK_SIZE):
            received += base64.b64decode(c.wait_for("file_chunk")["data"])
        c.wait_for("file_end")
        self.assertEqual(received, content)

        c.send({"type": "file_start", "filename": "back.txt",
                "size": len(content), "target": "webber"})
        ack = c.wait_for("file_start_ack")
        tid = ack["transfer_id"]
        for i in range(0, len(content), CHUNK_SIZE):
            c.send({"type": "file_chunk", "transfer_id": tid, "index": i // CHUNK_SIZE,
                    "data": base64.b64encode(content[i:i + CHUNK_SIZE]).decode("ascii")})
        c.send({"type": "file_end", "transfer_id": tid})
        ready = sse.wait_for("file_ready")
        status, _, raw = http_req(self.web_port, "GET", ready["url"])
        self.assertEqual(status, 200)
        self.assertEqual(raw, content)

        sse.alive = False
        http_req(self.web_port, "POST", "/api/logout?token=" + token)
        c.close()

    def test_04_self_private_no_duplicate(self):
        """私聊对象为自己时，只应收到一条消息（回归测试）"""
        c = RawClient(self.chat_port, "selfy")
        c.wait_for("login_ok")
        c.wait_for("user_list")
        c.sock.settimeout(0.3)

        c.send({"type": "msg", "content": "只显示一次", "target": "selfy"})
        c.wait_for("msg", timeout=2, content="只显示一次")

        end = time.time() + 0.5
        while time.time() < end:
            try:
                m = c.reader.read_message()
            except socket.timeout:
                break
            if m is None:
                break
            if m.get("type") == "msg" and m.get("content") == "只显示一次":
                raise AssertionError("私聊自己收到了重复消息")
            c.pending.append(m)
        c.close()


    def test_05_ai_assistant(self):
        """AI 助手：在线列表可见、私聊问答、群聊 @ 回复"""
        c = RawClient(self.chat_port, "aifan")
        hello = c.wait_for("login_ok")
        self.assertIn("AI助手", hello.get("users", []))
        c.wait_for("user_list")

        c.send({"type": "msg", "target": "AI助手", "content": "什么是三次握手"})
        echo = c.wait_for("msg", content="什么是三次握手")
        ans = c.wait_for("msg", sender="AI助手")
        self.assertEqual(echo["sender"], "aifan")
        self.assertIn("SYN", ans.get("content", ""))

        c.send({"type": "msg", "target": "all", "content": "@AI助手 粘包怎么解决"})
        reply = c.wait_for("msg", sender="AI助手")
        self.assertIn("JSON", reply.get("content", ""))
        c.close()

    def test_06_database_history(self):
        """SQLite 持久化：消息落库，history 请求能取回"""
        c = RawClient(self.chat_port, "dbuser")
        c.wait_for("login_ok"); c.wait_for("user_list")

        c.send({"type": "msg", "target": "all", "content": "这条消息要写进数据库"})
        c.wait_for("msg", content="这条消息要写进数据库")

        c.send({"type": "history", "scope": "all", "limit": 30})
        hist = c.wait_for("history_list")
        contents = [m["content"] for m in hist.get("messages", [])]
        self.assertIn("这条消息要写进数据库", contents)

        c.send({"type": "stats"})
        stats = c.wait_for("stats")
        self.assertGreaterEqual(stats.get("users", 0), 1)
        self.assertGreaterEqual(stats.get("messages", 0), 1)
        c.close()


if __name__ == "__main__":
    print("开始冒烟测试…\n")
    unittest.main(verbosity=2)
