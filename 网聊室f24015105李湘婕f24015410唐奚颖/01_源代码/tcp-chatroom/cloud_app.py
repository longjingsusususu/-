

import os
import socket
import threading

from server import ChatHandler, ChatState
from web_client import ChatWebBridge

BASE = os.path.dirname(os.path.abspath(__file__))


class _HandlerHost:
    """给 ChatHandler 提供 server.chat 的最小宿主对象"""

    def __init__(self, state):
        self.chat = state


def main():
    port = int(os.environ.get("PORT", "8000"))
    state = ChatState(
        os.path.join(BASE, "logs"),
        os.path.join(BASE, "chat_data", "chat.db"),
    )
    host = _HandlerHost(state)

    def connector():
        """返回网桥一侧的 socket，另一侧交给聊天核心的线程处理"""
        local_end, remote_end = socket.socketpair()
        threading.Thread(
            target=ChatHandler,
            args=(local_end, ("127.0.0.1", 0), host),
            daemon=True,
        ).start()
        return remote_end

    web = ChatWebBridge(
        "0.0.0.0", port,
        os.path.join(BASE, "static"),
        os.path.join(BASE, "downloads"),
        "127.0.0.1", 0,
        force_config=True,
        connector=connector,
    )
    print("[cloud] HTTP 0.0.0.0:%d | in-process TCP protocol bridge" % port,
          flush=True)
    web.serve_forever()


if __name__ == "__main__":
    main()
