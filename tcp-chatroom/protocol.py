

import base64
import json

DELIMITER = "\n"
ENCODING = "utf-8"
RECV_SIZE = 65536
MAX_FILE_SIZE = 20 * 1024 * 1024
CHUNK_SIZE = 4096


def encode(msg: dict) -> bytes:
    """把字典编码成可以发到 socket 上的字节串"""
    text = json.dumps(msg, ensure_ascii=False, separators=(",", ":"))
    return (text + DELIMITER).encode(ENCODING)


def decode(raw: bytes) -> dict:
    """把字节串解码成字典"""
    return json.loads(raw.decode(ENCODING))


def now() -> str:
    """当前时间 HH:MM:SS"""
    import datetime
    return datetime.datetime.now().strftime("%H:%M:%S")


def b64encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def b64decode(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


class MessageReader:
    """基于缓冲区的分行读取器：解决 TCP 粘包问题"""

    def __init__(self, sock):
        self.sock = sock
        self.buffer = b""

    def read_message(self):
        """
        返回一条完整消息（dict）。
        连接正常关闭时返回 None；出错时抛出异常。
        """
        sep = DELIMITER.encode(ENCODING)
        while True:
            idx = self.buffer.find(sep)
            if idx >= 0:
                line = self.buffer[:idx]
                self.buffer = self.buffer[idx + len(sep):]
                if not line.strip():
                    continue
                return json.loads(line.decode(ENCODING))

            chunk = self.sock.recv(RECV_SIZE)
            if not chunk:
                return None
            self.buffer += chunk

            if len(self.buffer) > 8 * 1024 * 1024:
                raise ValueError("message too large")


