
import datetime
import os
import sqlite3
import threading


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class ChatDB:
    def __init__(self, db_path):
        self.db_path = os.path.abspath(db_path)
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self.lock = threading.RLock()
        self._init()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init(self):
        with self.lock:
            conn = self._connect()
            try:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS users (
                        username   TEXT PRIMARY KEY,
                        first_seen TEXT NOT NULL,
                        last_seen  TEXT NOT NULL,
                        last_addr  TEXT,
                        login_count INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS messages (
                        id         INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts         TEXT NOT NULL,
                        sender     TEXT NOT NULL,
                        target     TEXT NOT NULL,
                        private    INTEGER NOT NULL DEFAULT 0,
                        content    TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages(ts);
                    CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages(sender);
                """)
                conn.commit()
            finally:
                conn.close()

    def record_login(self, username, addr=None):
        ts = now_text()
        with self.lock:
            conn = self._connect()
            try:
                conn.execute("""
                    INSERT INTO users(username, first_seen, last_seen, last_addr, login_count)
                    VALUES (?, ?, ?, ?, 1)
                    ON CONFLICT(username) DO UPDATE SET
                        last_seen = excluded.last_seen,
                        last_addr = excluded.last_addr,
                        login_count = users.login_count + 1
                """, (username, ts, ts, addr or ""))
                conn.commit()
            finally:
                conn.close()

    def save_message(self, sender, target, private, content):
        with self.lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO messages(ts, sender, target, private, content) VALUES (?,?,?,?,?)",
                    (now_text(), sender, str(target or "all"), 1 if private else 0, content))
                conn.commit()
            finally:
                conn.close()

    def history(self, limit=30, scope="all", username=None, peer=None):
        """返回历史消息列表（由新到旧）。

        scope = 'all'  查询群聊消息
                'user' 查询与 username 相关的私聊消息；
                       指定 peer 时只返回 username 与 peer 两人之间的对话。
        """
        limit = max(1, min(int(limit or 30), 200))
        with self.lock:
            conn = self._connect()
            try:
                if scope == "user" and username:
                    if peer and peer != username:
                       
                        rows = conn.execute("""
                            SELECT ts, sender, target, private, content
                            FROM messages
                            WHERE private = 1
                              AND ((sender = ? AND target = ?) OR (sender = ? AND target = ?))
                            ORDER BY id DESC LIMIT ?
                        """, (username, peer, peer, username, limit)).fetchall()
                    else:
                        rows = conn.execute("""
                            SELECT ts, sender, target, private, content
                            FROM messages
                            WHERE private = 1 AND (sender = ? OR target = ?)
                            ORDER BY id DESC LIMIT ?
                        """, (username, username, limit)).fetchall()
                else:
                    rows = conn.execute("""
                        SELECT ts, sender, target, private, content
                        FROM messages WHERE private = 0
                        ORDER BY id DESC LIMIT ?
                    """, (limit,)).fetchall()
            finally:
                conn.close()
        return [{"time": r[0], "sender": r[1], "target": r[2],
                 "private": bool(r[3]), "content": r[4]} for r in reversed(rows)]

    def stats(self):
        with self.lock:
            conn = self._connect()
            try:
                users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                msgs = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            finally:
                conn.close()
        return {"users": users, "messages": msgs}
