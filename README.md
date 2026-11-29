# 多线程 TCP 聊天室

计算机网络课程设计。用 Python 实现多用户聊天室，支持群聊、私聊、在线用户列表、文件传输和消息历史。

**[快速开始](#快速开始) · [源码](tcp-chatroom/) · [实验报告](docs/实验报告.md) · [答辩 PPT](docs/多线程TCP聊天室汇报-7分钟版.pptx)**

## 快速开始

需要 **Python 3.9+**。项目只使用 Python 标准库，无需安装第三方依赖。

Windows 可以进入 `tcp-chatroom/` 双击 [`start_chat.bat`](tcp-chatroom/start_chat.bat)，也可以从仓库根目录运行以下命令。

```sh
cd tcp-chatroom
python run_demo.py
```

打开终端显示的网页地址，默认是 `http://127.0.0.1:8080`。用两个浏览器标签页分别登录不同昵称，就能互发消息和文件。跨设备和命令行用法见[运行说明](tcp-chatroom/README.md)。

## 目录结构

| 位置 | 内容 |
| --- | --- |
| [`tcp-chatroom/`](tcp-chatroom/) | TCP 服务端、浏览器和命令行客户端、启动脚本及测试 |
| [`docs/`](docs/) | 实验报告、答辩 PPT 和原演示地址记录 |

浏览器通过 HTTP/SSE 网桥与多线程 TCP 服务端通信，命令行客户端直接连接服务端。TCP 消息使用 JSON Lines 编码，SQLite 保存聊天历史。群聊中可用 `@AI助手` 调用本地问答。

## 自动化测试

在 `tcp-chatroom/` 目录运行。前端检查需要 Node.js。

```sh
python test_smoke.py
python test_privacy.py
node test_frontend_isolation.js
```
