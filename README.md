# 多线程 TCP 聊天室

计算机网络课程设计。用 Python 实现多用户群聊、私聊和文件传输，支持浏览器和命令行客户端。消息历史存储在 SQLite，本地问答助手可在群聊中通过 `@AI助手` 调用。

**[快速开始](#快速开始) · [源码目录](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/) · [实验报告](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/实验报告.md) · [答辩 PPT](网聊室f24015105李湘婕f24015410唐奚颖/多线程TCP聊天室汇报-7分钟版.pptx)**

## 快速开始

准备 **Python 3.9+**。项目仅使用 Python 标准库，启动前无需安装第三方包。

**Windows** 可在源码目录双击 [`start_chat.bat`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/start_chat.bat)。也可从仓库根目录运行以下命令。

```sh
cd "网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom"
python run_demo.py
```

打开终端显示的网页地址（默认 `http://127.0.0.1:8080`）。用两个浏览器标签页分别登录不同昵称，就能互发消息和文件。

**局域网演示**可双击 [`一键局域网测试.bat`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/一键局域网测试.bat)，再把终端显示的地址发给同一局域网内的同学。脚本会尝试添加 Windows 防火墙放行规则。命令行客户端和分开启动的用法见[源码说明](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/README.md)。

## 代码结构

浏览器通过 HTTP/SSE 网桥与多线程 TCP 服务端通信。命令行客户端直接连接 TCP 服务端。TCP 消息采用 JSON Lines 格式。

| 源码入口 | 职责 |
| --- | --- |
| [`server.py`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/server.py) · [`protocol.py`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/protocol.py) | 管理并发连接、转发消息、编解码 TCP 消息 |
| [`web_client.py`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/web_client.py) · [`static/`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/static/) | 提供 Web 网桥和浏览器界面 |
| [`cli_client.py`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/cli_client.py) | 从终端连接聊天室 |
| [`db.py`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/db.py) · [`ai_assistant.py`](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/ai_assistant.py) | 保存消息历史、处理本地规则问答 |

## 课程材料

| 材料 | 内容 |
| --- | --- |
| [实验报告](网聊室f24015105李湘婕f24015410唐奚颖/01_源代码/tcp-chatroom/实验报告.md) | 系统设计、通信协议、实现与测试记录 |
| [答辩 PPT](网聊室f24015105李湘婕f24015410唐奚颖/多线程TCP聊天室汇报-7分钟版.pptx) | 7 分钟汇报幻灯片 |
| [在线演示地址记录](网聊室f24015105李湘婕f24015410唐奚颖/网聊室链接.txt) | 课程材料里记录的线上演示入口 |

## 自动化测试

在 `tcp-chatroom` 目录运行。前端测试需要 Node.js。

```sh
python test_smoke.py
python test_privacy.py
node test_frontend_isolation.js
```

新运行实例按需生成 `chat_data/`、`logs/` 和 `downloads/`，分别存放 SQLite 数据库、运行日志和接收的文件。需要保存历史记录时，请单独备份这些本地文件。
