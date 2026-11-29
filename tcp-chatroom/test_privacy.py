
import json
import os
import socket
import tempfile
import threading
import time
import urllib.parse
import urllib.request

from protocol import MessageReader, encode
from server import ChatHandler, ChatState, ChatTCPServer
from web_client import ChatWebBridge

PASS = []


def check(cond, label):
    if not cond:
        raise AssertionError(label)
    PASS.append(label)
    print("  [OK]", label)


class Peer:
    """一个原始 TCP 客户端"""

    def __init__(self, port, name):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.reader = MessageReader(self.sock)
        self.sock.sendall(encode({"type": "login", "username": name}))
        reply = self.reader.read_message()
        assert reply.get("type") == "login_ok", reply
        self.name = name
        self.drain()

    def drain(self, wait=0.25):
        """收集这段时间内的所有消息（超时用 socket timeout 实现）"""
        out = []
        self.sock.settimeout(wait)
        try:
            while True:
                m = self.reader.read_message()
                if m is None:
                    break
                out.append(m)
        except socket.timeout:
            pass
        finally:
            self.sock.settimeout(5)
        return out

    def send(self, msg):
        self.sock.sendall(encode(msg))

    def msgs(self, items):
        return [m for m in items if m.get("type") == "msg"]


def http_json(url, data=None, method=None):
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    tmp = tempfile.mkdtemp(prefix="chat_privacy_")
    chat = ChatTCPServer("127.0.0.1", 0,
                         os.path.join(tmp, "logs"),
                         os.path.join(tmp, "chat_data", "chat.db"))
    chat_port = chat.server_address[1]
    web = ChatWebBridge("127.0.0.1", 0,
                        os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"),
                        os.path.join(tmp, "downloads"), "127.0.0.1", chat_port)
    web_port = web.server_address[1]
    threading.Thread(target=chat.serve_forever, daemon=True).start()
    threading.Thread(target=web.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % web_port

    try:
        a = Peer(chat_port, "隐私甲")
        b = Peer(chat_port, "隐私乙")
        c = Peer(chat_port, "围观丙")
        a.drain(); b.drain(); c.drain()

        print("\n[1] 私聊只发给对方和发送者")
        a.send({"type": "msg", "target": "隐私乙", "content": "财务密码是 9527"})
        time.sleep(0.2)
        got_b = b.msgs(b.drain())
        got_a = a.msgs(a.drain())
        got_c = c.msgs(c.drain())
        check(len(got_b) == 1 and got_b[0]["private"] is True, "私聊到达接收方")
        check(len(got_a) == 1 and got_a[0]["private"] is True, "发送方收到自己的回显")
        check(not got_c, "第三方完全收不到这条私聊")

        print("\n[2] 群聊里不出现私聊内容")
        a.send({"type": "msg", "target": "all", "content": "大家早上好"})
        time.sleep(0.2)
        for who, peer in (("发送方", a), ("群成员", c)):
            items = peer.msgs(peer.drain())
            check(any("大家早上好" in m["content"] for m in items), who + "收到群聊")
            check(not any("9527" in m["content"] for m in items), who + "的群聊里没有私聊内容")

        print("\n[3] A 与 C 的私聊也不会出现在 A-B 会话")
        a.send({"type": "msg", "target": "围观丙", "content": "另一段秘密 8848"})
        time.sleep(0.2)
        check(any("8848" in m["content"] for m in c.msgs(c.drain())), "C 收到 A-C 私聊")
        b_after = b.msgs(b.drain())
        check(not any("8848" in m["content"] for m in b_after), "B 看不到 A 和 C 的私聊")

        print("\n[4] 历史查询按联系人严格过滤")
        a.send({"type": "history", "scope": "user", "peer": "隐私乙", "limit": 50})
        h_ab = None
        a.sock.settimeout(3)
        while True:
            m = a.reader.read_message()
            if m and m.get("type") == "history_list":
                h_ab = m["messages"]
                break
        a.sock.settimeout(5)
        contents_ab = [m["content"] for m in h_ab]
        check("财务密码是 9527" in contents_ab and "另一段秘密 8848" not in contents_ab,
              "peer=隐私乙 只包含 A-B 对话")

        a.send({"type": "history", "scope": "user", "peer": "围观丙", "limit": 50})
        h_ac = None
        a.sock.settimeout(3)
        while True:
            m = a.reader.read_message()
            if m and m.get("type") == "history_list":
                h_ac = m["messages"]
                break
        a.sock.settimeout(5)
        contents_ac = [m["content"] for m in h_ac]
        check("另一段秘密 8848" in contents_ac and "财务密码是 9527" not in contents_ac,
              "peer=围观丙 只包含 A-C 对话")

        print("\n[5] Web 会话（SSE 队列）同样隔离")
        w1 = http_json(base + "/api/login", json.dumps(
            {"username": "网页甲", "host": "127.0.0.1", "port": chat_port}).encode())
        w2 = http_json(base + "/api/login", json.dumps(
            {"username": "网页乙", "host": "127.0.0.1", "port": chat_port}).encode())
        w3 = http_json(base + "/api/login", json.dumps(
            {"username": "网页丙", "host": "127.0.0.1", "port": chat_port}).encode())
        check(w1.get("ok") and w2.get("ok") and w3.get("ok"), "三个网页会话登录成功")
        s1 = web.sessions[w1["token"]]
        s2 = web.sessions[w2["token"]]
        s3 = web.sessions[w3["token"]]
        for s in (s1, s2, s3):
            s.q.queue.clear()
        http_json(base + "/api/send?token=" + w1["token"], json.dumps(
            {"content": "只给网页乙的秘密 1357", "target": "网页乙"}).encode())
        time.sleep(0.3)
        q1 = [m for m in list(s1.q.queue) if m.get("type") == "msg"]
        q2 = [m for m in list(s2.q.queue) if m.get("type") == "msg"]
        q3 = [m for m in list(s3.q.queue) if m.get("type") == "msg"]
        check(any("1357" in m["content"] for m in q2), "网页接收方收到私聊")
        check(any("1357" in m["content"] for m in q1), "发送方网页收到自己的回显")
        check(not any("1357" in m["content"] for m in q3), "第三方网页会话收不到私聊")

        print("\n[6] Web 历史 API 的 peer 过滤")
        hist = http_json(base + "/api/history?token=" + w1["token"] +
                         "&scope=user&peer=" + urllib.parse.quote("网页乙") + "&limit=50")
        check(all("9527" not in m["content"] for m in hist["messages"]),
              "网页查 A-B 历史不会混入其它人的私聊")
        check(any("1357" in m["content"] for m in hist["messages"]),
              "网页查 A-B 历史能读到自己的对话")

        print("\n[7] 私聊文件事件带会话归属")
        b.drain(); c.drain()
        a.send({"type": "file_start", "filename": "机密.txt", "size": 4,
                "target": "隐私乙"})
        time.sleep(0.2)
        offer_b = [m for m in b.drain() if m.get("type") == "file_offer"]
        offer_c = [m for m in c.drain() if m.get("type") == "file_offer"]
        check(len(offer_b) == 1, "接收方收到私聊文件邀约")
        check(not offer_c, "第三方收不到私聊文件邀约")
        tid = offer_b[0]["transfer_id"]
        a.send({"type": "file_chunk", "transfer_id": tid, "index": 0, "data": "YWJjZA=="})
        a.send({"type": "file_end", "transfer_id": tid})
        time.sleep(0.2)
        end_b = [m for m in b.drain() if m.get("type") == "file_end"]
        check(bool(end_b) and end_b[0].get("private") is True and
              end_b[0].get("target") == "隐私乙", "file_end 带有私聊会话标记")

        print("\n[8] 云端进程内连接模式（socketpair）")
        class Host:
            def __init__(self, state): self.chat = state
        cloud_state = ChatState(os.path.join(tmp, "cloud_logs"),
                                os.path.join(tmp, "cloud_db", "chat.db"))
        cloud_host = Host(cloud_state)

        def connector():
            left, right = socket.socketpair()
            threading.Thread(target=ChatHandler,
                             args=(left, ("127.0.0.1", 0), cloud_host),
                             daemon=True).start()
            return right

        cloud_web = ChatWebBridge(
            "127.0.0.1", 0,
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"),
            os.path.join(tmp, "cloud_downloads"),
            "127.0.0.1", 0, force_config=True, connector=connector)
        cloud_base = "http://127.0.0.1:%d" % cloud_web.server_address[1]
        threading.Thread(target=cloud_web.serve_forever, daemon=True).start()
        try:
            cu = ["云甲", "云乙", "云丙"]
            ct = []
            for name in cu:
                r = http_json(cloud_base + "/api/login", json.dumps(
                    {"username": name, "host": "127.0.0.1", "port": 0}).encode())
                assert r.get("ok"), r
                ct.append(r["token"])
            sessions = [cloud_web.sessions[t] for t in ct]
            for s in sessions:
                s.q.queue.clear()
            http_json(cloud_base + "/api/send?token=" + ct[0], json.dumps(
                {"content": "云端私密 2468", "target": cu[1]}).encode())
            time.sleep(0.3)
            queues = [[m.get("content", "") for m in list(s.q.queue)
                       if m.get("type") == "msg"] for s in sessions]
            check(any("2468" in x for x in queues[1]), "云端接收方收到私聊")
            check(not any("2468" in x for x in queues[2]), "云端第三方收不到私聊")
        finally:
            cloud_web.shutdown(); cloud_web.server_close()

        print("\n全部 %d 项检查通过。" % len(PASS))
    finally:
        chat.shutdown(); chat.server_close()
        web.shutdown(); web.server_close()


if __name__ == "__main__":
    main()
