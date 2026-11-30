
import random
import re

AI_NAME = "AI助手"


KNOWLEDGE = [
    (("三次握手", "握手", "syn"),
     "TCP 三次握手：客户端发 SYN → 服务端回 SYN+ACK → 客户端发 ACK。"
     "目的是双方确认各自的发送和接收能力都正常，并同步初始序列号。"),
    (("四次挥手", "挥手", "fin"),
     "TCP 四次挥手：主动方发 FIN，被动方回 ACK；被动方再发 FIN，主动方回 ACK。"
     "因为 TCP 是全双工的，两个方向要分别关闭。"),
    (("粘包", "拆包", "分包"),
     "TCP 是字节流协议，没有消息边界，连续发送可能被合并（粘包）。"
     "本项目用 JSON Lines：每条消息以 \\n 结尾，接收端按行切分即可还原边界。"),
    (("多线程", "并发", "线程"),
     "服务端用 ThreadingTCPServer，每个客户端连接分配一个独立线程；"
     "共享的在线用户字典用 RLock 保护，每个连接单独 send_lock 防止消息交错。"),
    (("私聊", "点对点"),
     "私聊由服务端按目标用户名定向转发：消息里带 target 字段，服务端只在字典中"
     "找到对应连接并投递，其他用户收不到。"),
    (("文件传输", "传文件", "分片"),
     "文件按 4KB 分片、base64 编码后走同一条 TCP 连接；先发 file_start 拿到"
     "transfer_id 回执，再逐片发送，最后 file_end 通知接收方落盘。"),
    (("socket", "套接字", "端口", "ip"),
     "Socket 是网络编程的端点：IP 定位主机，端口定位进程。"
     "服务端 bind+listen+accept，客户端 connect，之后用 recv/sendall 收发字节流。"),
    (("数据库", "sqlite", "持久化", "历史"),
     "本项目用标准库 sqlite3 建了 users 和 messages 两张表：登录信息、群聊私聊消息"
     "都会落库，网页点 History 按钮可以查询最近消息。"),
    (("局域网", "跨机", "防火墙", "ipconfig"),
     "跨机时服务端监听 0.0.0.0:8888，客户端填教师机的真实局域网 IP（不是 127.0.0.1）；"
     "若连不上，先在教师机放行防火墙 TCP 8888 端口。"),
    ((" tkinter ", "gui", "界面", "美化"),
     "本项目的图形界面是浏览器页面（HTTP + SSE），零第三方依赖；"
     "采用毛玻璃面板、渐变光斑、消息气泡和深浅主题，比 Tkinter 更现代。"),
    (("答辩", "报告", "亮点"),
     "答辩可以讲四点：JSON Lines 解决粘包、多线程并发与锁、应用层协议设计、"
     "文件分片传输；再演示多标签页群聊和私聊，基本稳过。"),
]

SMALL_TALK = [
    "收到！还有什么想聊的？",
    "嗯嗯，我在。可以问我 TCP、粘包、多线程这些问题哦。",
    "这个问题挺有意思，不过我还在学习中～",
    "聊天室运行得很稳定，放心大胆地发消息吧 😄",
]

GREETINGS = ("你好", "您好", "hi", "hello", "嗨", "哈喽")


def _reply_knowledge(text):
    low = text.lower()
    for keywords, answer in KNOWLEDGE:
        if any(k.strip().lower() in low for k in keywords):
            return answer
    return None


def reply(question, sender=""):
    """根据问题生成回答。替换这个函数即可接入真正的大模型 API。"""
    text = str(question or "").strip()
    if not text:
        return "你好像还没说话呢～"

    if text in ("帮助", "/help", "help", "?"):
        return ("我是 AI助手 🤖 可以问我：TCP三次握手、四次挥手、粘包怎么解决、"
                "多线程并发、私聊怎么实现、文件分片传输、数据库、局域网跨机、答辩亮点…"
                "也可以直接和我闲聊。")

    ans = _reply_knowledge(text)
    if ans:
        return ans

    if any(g in text.lower() for g in GREETINGS):
        return f"你好，{sender or '同学'}！我是 AI助手 🤖 有问题尽管问我。"

    if text.endswith("吗") or text.endswith("？") or text.endswith("?"):
        return random.choice([
            "这是个好问题。简单说：可以，关键是做好边界识别和并发保护。",
            "我觉得可行，建议先用最小例子验证一下思路。",
            "可以试试看，遇到问题把错误信息发出来，我帮你分析。",
        ])

    return random.choice(SMALL_TALK)


def is_mention(content):
    """判断群聊消息是否在 @AI助手"""
    text = str(content or "")
    return bool(re.search(r"@\s*" + re.escape(AI_NAME), text, re.IGNORECASE)) \
        or bool(re.search(r"@\s*AI\b", text, re.IGNORECASE))
