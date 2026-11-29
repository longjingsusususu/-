# 多线程 TCP 聊天室（计算机网络课程设计）

一个**零第三方依赖**、可直接运行的 TCP 多人聊天室。包含群聊、私聊、在线用户列表、上下线通知、文件传输、断线自动重连、运行日志，以及经过完整视觉升级的浏览器图形界面（浅色/深色主题、毛玻璃面板、渐变背景动效、消息入场动画、日期分隔线）。

**新增加分项**：SQLite 数据库持久化（用户登录 + 消息历史）、内置 AI 助手（群聊 @ / 私聊问答）、局域网跨机一键脚本（教师机/学生机拓扑），完全对标《局域网聊天室实验指导书》与课程设计的"完整系统 + 前后端 + 数据库 + AI"要求。

## 为什么选这个题

- 考点密集：Socket、TCP 粘包、多线程并发、线程同步、应用层协议设计、文件分片传输、C/S 架构。
- 代码量适中：核心代码约 900 行，答辩讲得清楚，不容易翻车。
- 演示效果好：多开几个浏览器标签页就是"多个用户"，群聊/私聊/传文件当场可演示。
- 加分项齐全：GUI、日志、异常处理与自动重连、进度条、在线人数统计、图文报告。

## 目录结构

```
tcp-chatroom/
├── protocol.py       公共协议：JSON Lines 编解码、粘包处理、常量
├── server.py         多线程 TCP 服务端（核心）
├── web_client.py     Web 网桥：HTTP/SSE <-> TCP，纯标准库
├── cli_client.py     命令行客户端（备用演示 / 调试）
├── cloud_app.py      云端运行入口，网页端口读取 PORT 环境变量
├── db.py             SQLite 持久化：用户表 + 消息表（新）
├── ai_assistant.py   内置 AI 助手规则引擎（新）
├── run_demo.py       一键启动脚本
├── start_chat.bat    Windows 双击启动器（单机演示）
├── start_server_lan.bat  教师机启动 TCP 服务端 + 防火墙放行（新）
├── start_lan_web.bat     局域网网页版一键启动（新）
├── lan_test.py           一键局域网测试：自动检测IP、放行端口、打印分享网址、双人自测（新）
├── 一键局域网测试.bat    双击运行 lan_test.py（新）
├── test_smoke.py     自动化测试（6 组用例）
├── test_privacy.py   私聊、历史记录和会话隔离检查
├── test_frontend_isolation.js  前端会话隔离检查
├── static/
│   ├── index.html    浏览器界面结构
│   ├── style.css     界面样式（双主题）
│   └── app.js        前端交互、SSE、AI/历史抽屉
├── logs/             服务端运行日志（自动生成）
├── chat_data/        SQLite 数据库 chat.db（自动生成）
└── downloads/        接收到的文件（自动生成）
```

课程设计材料见[实验报告](../docs/实验报告.md)和[答辩 PPT](../docs/多线程TCP聊天室汇报-7分钟版.pptx)。

## 快速开始

### 方式 A：一键演示（推荐答辩用）

Windows 下直接**双击 `start_chat.bat`** 即可，脚本会自动查找 Python 并启动，不用打开命令行。

等效的命令行方式：

```bash
cd tcp-chatroom
python run_demo.py
```

脚本会自动启动服务端和网页网桥，并打开浏览器。登录框里的服务器地址和端口会**自动从网桥读取**（网桥提供 `/api/config`），你只需要填昵称。多开几个标签页，用不同昵称登录即可演示多人聊天。

也可以通过 URL 参数覆盖，例如 `http://127.0.0.1:8080/?chatPort=9000`。

### 方式 A2：把网址发给同学一起聊天（推荐）

双击 **`一键局域网测试.bat`**（等价命令 `python lan_test.py`）。它会自动检测本机 IPv4、尝试放行防火墙、启动 TCP 服务端和网页，并在窗口里打印一条可直接转发的网址，例如 `http://192.168.31.157:49858`；同时自动模拟两位同学入群聊天做自测。端口被占用时会自动换端口并打印实际网址。

同学在同一局域网下打开这个网址，**只需填一个不重复的昵称**，服务器地址会自动填成你的 IP，不需要任何配置；之后群聊、私聊、文件传输、AI 问答、历史消息都可用。注意你的黑窗口不能关，关了同学就掉线。

**手机端**：同一 WiFi 下用手机浏览器打开同一网址即可，界面自动切换为手机布局——会话列表收进左上角 ☰ 抽屉、触控按钮加大、适配刘海屏安全区与动态视口高度（软键盘弹出不影响输入）。

也可以双击 `start_lan_web.bat` 优先使用 8888/8080 端口（被占用时自动顺延）。若用命令行客户端：教师机双击 `start_server_lan.bat`，学生机执行 `python cli_client.py --host 教师机IP --port 8888 --user 昵称`。客户端不能填 `127.0.0.1`，必须填教师机真实局域网 IP；连不上时检查防火墙和是否同一网段。

### 方式 B：分开启动（更接近真实部署）

```bash
# 终端 1：聊天服务端
python server.py --host 0.0.0.0 --port 8888

# 终端 2：Web 网桥
python web_client.py --chat-host 127.0.0.1 --chat-port 8888 --port 8080

# 浏览器打开 http://127.0.0.1:8080
# 也可以用命令行客户端：
python cli_client.py --user 小明
```

一键演示脚本会在默认端口被占用时选择空闲端口，请使用终端显示的实际地址。分开启动时，可以通过 `--port` 手动选择端口。改变 TCP 端口后，将同一个端口传给网桥的 `--chat-port`。

### 方式 C：跑测试

```bash
python test_smoke.py
python test_privacy.py
node test_frontend_isolation.js
```

冒烟测试覆盖登录、群聊、私聊、文件传输、Web 网桥、私聊去重、本地问答和数据库历史。前端会话隔离测试需要 Node.js。

## 功能清单

| 功能 | 说明 | 实现位置 |
|---|---|---|
| 多用户并发 | 每个 TCP 连接一个线程，`ThreadingTCPServer` | `server.py` |
| 登录校验 | 用户名非空、长度限制、重名拒绝 | `server.py` / `ChatHandler.handle` |
| 群聊 | 消息广播给所有在线用户（含发送者本人） | `server.py` / `_handle_msg` |
| 私聊 | 点击在线用户切换目标，或输入 `/w 张三 你好` | `static/app.js` |
| 在线列表 | 任何人上下线都广播新的用户列表 | `server.py` / `send_user_list` |
| 文件传输 | 服务端按 4KB 分片转发，网页显示进度条并自动下载 | `server.py` / `web_client.py` |
| 断线重连 | 网桥每 2 秒自动重连 TCP 服务端并重新登录 | `web_client.py` / `_reconnect` |
| 日志 | 按日期写入 `logs/chat_YYYY-MM-DD.log` | `server.py` / `ChatState` |
| 粘包处理 | JSON Lines + 接收缓冲区按 `\n` 切分 | `protocol.py` / `MessageReader` |
| 线程安全 | 共享用户字典用 `RLock`，每个连接单独 `send_lock` | `server.py` |
| XSS 防护 | 前端所有用户内容经过 HTML 转义 | `static/app.js` / `esc()` |
| 主题切换 | 浅色 / 深色一键切换并记住偏好 | `static/app.js` / `applyTheme()` |
| 视觉动效 | 渐变光斑背景、消息滑入、按钮反馈、进度条流光 | `static/style.css` |
| 数据库持久化 | users / messages 两张表，登录与消息落库 | `db.py` / `ChatDB` |
| 历史消息 | 网页 🕘 按钮查询群聊/私聊历史 | `server.py` + `/api/history` |
| AI 助手 | 私聊问答、群聊 @AI助手，内置课程知识库 | `ai_assistant.py` |
| 跨机脚本 | 防火墙放行 + 显示 IPv4，一键局域网部署 | `start_*lan*.bat` |
| 一键局域网测试 | 自动检测 IP、端口顺延、打印分享网址、模拟双人入群自测 | `lan_test.py` / `一键局域网测试.bat` |

## 协议速查

一行一个 JSON 对象，以 `\n` 结尾。

客户端 → 服务端：`login`、`msg`、`file_start`、`file_chunk`、`file_end`、`ping`、`history`、`stats`、`logout`

服务端 → 客户端：`login_ok`、`login_fail`、`file_start_ack`、`msg`、`notice`、`user_list`、`file_offer`、`file_chunk`、`file_end`、`file_cancel`、`pong`、`history_list`、`stats`、`error`

Web 网桥额外事件：`disconnected`、`reconnected`、`file_ready`

完整字段定义见 `protocol.py` 末尾注释。

## 常见问题

- **网页打不开**：确认 `web_client.py` 或 `run_demo.py` 正在运行，端口默认是 8080。
- **登录失败提示"连接被拒绝"**：TCP 服务端没启动。地址和端口默认由网页自动读取，若用 URL 参数 `chatPort` 覆盖过，请确认该端口确实是服务端端口。
- **用户名被占用**：同一个用户名不能重复登录，换个昵称即可。
- **文件没有下载**：接收方文件保存在 `downloads/`，消息气泡里的文件名是可点下载链接。
- **换端口演示**：`run_demo.py --chat-port 9000 --web-port 8081`，然后网页登录框填 9000。

## 环境要求

Python 3.9+，仅使用标准库（`socket`、`threading`、`socketserver`、`http.server`、`sqlite3`）。本机演示无需安装第三方包、联网或配置 API Key，问答助手使用本地规则。
