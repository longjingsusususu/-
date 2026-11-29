const $ = (id) => document.getElementById(id);

let token = null;
let username = '';
let target = 'all';
let users = [];
let source = null;
let toastTimer = null;
let historyScope = 'all';
let historyPeer = null;
const AI_NAME = 'AI助手';

const COLORS = ['#4f6bed', '#0ea5e9', '#10b981', '#f59e0b', '#ef4444',
                '#8b5cf6', '#ec4899', '#14b8a6', '#f97316', '#6366f1'];
const EMOJIS = ['😀','😂','🥰','😎','🤔','😭','😱','🥳','👍','👏','🙏','💪',
                '❤️','🔥','🎉','✨','🌈','☀️','🍀','🎁','🐶','🐱','🚀','💻'];

/* ---------- 会话隔离：每个会话各自保存消息节点 ----------
   key = 'all' 表示群聊大厅，key = 用户名表示与该用户的私聊会话。
   私聊消息只会进入它所属的会话，不会出现在群聊或别人的会话里。 */
const conversations = new Map();
function conv(key) {
  if (!conversations.has(key)) {
    conversations.set(key, {nodes: [], lastDay: null, unread: 0});
  }
  return conversations.get(key);
}
function peerOf(m) {
  // 一条私聊消息中，除了我之外的那个人
  if (m.sender === username) return m.target || 'all';
  return m.sender || 'all';
}
function convKeyOf(m) {
  if (m.private) return peerOf(m);
  if (m.target && m.target !== 'all') return peerOf(m);   // 私聊文件
  return 'all';
}

/* ---------- 工具 ---------- */
function esc(s) {
  return String(s).replace(/[&<>"']/g, c =>
    ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function colorOf(name) {
  let h = 0;
  for (const ch of String(name)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return COLORS[h % COLORS.length];
}
function initial(name) {
  return String(name || '?').trim().charAt(0).toUpperCase();
}
function avatarHtml(name, cls) {
  return `<span class="${cls}" style="background:${colorOf(name)}">${esc(initial(name))}</span>`;
}
function scrollBottom() {
  const box = $('messages');
  box.scrollTop = box.scrollHeight;
}
function toast(text) {
  const el = $('toast');
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
}
function fmtSize(n) {
  n = Number(n) || 0;
  return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB'
       : n >= 1024 ? (n / 1024).toFixed(1) + ' KB' : n + ' B';
}
function systemNode(text) {
  const div = document.createElement('div');
  div.className = 'system-msg';
  div.innerHTML = `<span>${esc(text)}</span>`;
  return div;
}

/* ---------- 渲染 ---------- */
function appendTo(key, node) {
  const c = conv(key);
  c.nodes.push(node);
  if (key === target) {
    $('messages').appendChild(node);
    scrollBottom();
  } else {
    c.unread += 1;
    renderUsers();   // 侧栏显示未读角标
  }
}
function renderConversation() {
  const box = $('messages');
  box.replaceChildren();
  const c = conv(target);
  if (!c.nodes.length) {
    const w = document.createElement('div');
    w.className = 'welcome';
    w.innerHTML = target === 'all'
      ? '<div class="welcome-icon">👋</div><h3>欢迎来到群聊大厅</h3><p>群聊消息会广播给所有在线用户</p>'
      : `<div class="welcome-icon">🔒</div><h3>与 ${esc(target)} 的私聊</h3><p>只有你和 ${esc(target)} 能看到这些消息，别人看不到</p>`;
    box.appendChild(w);
    return;
  }
  c.nodes.forEach(n => box.appendChild(n));
  c.unread = 0;
  scrollBottom();
}
function addSystem(text, key) {
  appendTo(key || target, systemNode(text));
}
function addMessage(m) {
  const key = convKeyOf(m);
  const c = conv(key);
  const day = new Date().toLocaleDateString('zh-CN', {month: 'long', day: 'numeric'});
  if (day !== c.lastDay) {
    c.lastDay = day;
    const d = document.createElement('div');
    d.className = 'date-divider';
    d.innerHTML = `<span>${esc(day)}</span>`;
    c.nodes.push(d);
    if (key === target) $('messages').appendChild(d);
  }
  const mine = m.sender === username;
  const div = document.createElement('div');
  div.className = 'msg' + (mine ? ' mine' : '');
  const privateTag = m.private ? '<span class="tag-private">私聊</span>' : '';
  const meta = `<b>${esc(m.sender || '')}</b> <span>${esc(m.time || '')}</span>${privateTag}`;

  if (m.type === 'file_ready') {
    div.innerHTML = `
      ${avatarHtml(m.sender, 'avatar')}
      <div class="msg-body">
        <div class="msg-meta">${meta}</div>
        <div class="bubble file-bubble">
          <span class="file-icon">📄</span>
          <span class="file-info">
            <a href="${esc(m.url)}" download>${esc(m.filename)}</a>
            <span class="file-size">${fmtSize(m.size)} · 点击下载</span>
          </span>
        </div>
      </div>`;
  } else if (m.type === 'file_offer') {
    div.innerHTML = `
      ${avatarHtml(m.sender, 'avatar')}
      <div class="msg-body">
        <div class="msg-meta">${meta}</div>
        <div class="bubble file-bubble">
          <span class="file-icon">📎</span>
          <span class="file-info"><b>${esc(m.filename)}</b>
          <span class="file-size">正在接收 ${fmtSize(m.size)} …</span></span>
        </div>
      </div>`;
  } else {
    div.innerHTML = `
      ${avatarHtml(m.sender, 'avatar')}
      <div class="msg-body">
        <div class="msg-meta">${meta}</div>
        <div class="bubble">${esc(m.content)}</div>
      </div>`;
  }
  appendTo(key, div);
}
function renderUsers() {
  $('online-count').textContent = users.length;
  const box = $('user-list');
  box.innerHTML = '';
  users.forEach(name => {
    const btn = document.createElement('button');
    const isAI = name === AI_NAME;
    const unread = conv(name).unread;
    btn.className = 'user-item' + (target === name ? ' active' : '') + (isAI ? ' ai-user' : '');
    const badge = isAI ? '<span class="ai-tag">AI</span>' : (name === username ? '（我）' : '');
    btn.innerHTML = `${isAI ? '<span class="user-avatar" style="background:linear-gradient(135deg,#8b5cf6,#4f6bed)">🤖</span>'
                          : avatarHtml(name, 'user-avatar')}
      <span class="user-name">${esc(name)}${badge}</span>
      ${unread ? `<span class="unread-dot">${unread}</span>` : '<span class="user-dot"></span>'}`;
    btn.onclick = () => selectTarget(name);
    box.appendChild(btn);
  });
}
function selectTarget(name) {
  target = name;
  const isAI = name === AI_NAME;
  $('chat-title').textContent = '与 ' + name + ' 私聊';
  $('chat-hint').textContent = isAI ? '内置 AI 助手 · 可以问 TCP、粘包、多线程等课程问题'
                                    : '只有 ' + name + ' 能看到这些消息';
  $('target-tip').textContent = '发送给：' + name;
  $('chat-avatar').textContent = isAI ? '🤖' : initial(name);
  $('chat-avatar').style.background = isAI ? 'linear-gradient(135deg,#8b5cf6,#4f6bed)' : colorOf(name);
  $('room-all').classList.remove('active');
  renderConversation();
  renderUsers();
  closeSidebar();
  $('input').focus();
}
function selectAll() {
  target = 'all';
  $('chat-title').textContent = '群聊大厅';
  $('chat-hint').textContent = '消息会广播给所有在线用户';
  $('target-tip').textContent = '发送给：所有人';
  $('chat-avatar').textContent = '#';
  $('chat-avatar').style.background = '';
  $('room-all').classList.add('active');
  renderConversation();
  renderUsers();
  closeSidebar();
  $('input').focus();
}
function setStatus(online, text) {
  const el = $('conn-status');
  el.className = 'status-badge ' + (online ? 'online' : 'offline');
  el.innerHTML = `<span></span>${esc(text)}`;
}

/* ---------- 历史消息抽屉（SQLite 持久化，按会话过滤） ---------- */
async function openHistory(scope, peer) {
  historyScope = scope || 'all';
  historyPeer = (scope === 'user') ? (peer || null) : null;
  $('tab-all').classList.toggle('active', historyScope === 'all');
  $('tab-private').classList.toggle('active', historyScope === 'user');
  const title = $('history-title');
  if (title) title.textContent = historyPeer ? ('与 ' + historyPeer + ' 的私聊历史') : '历史消息';
  $('history-drawer').hidden = false;
  const box = $('history-list');
  box.innerHTML = '<p class="history-empty">正在从数据库读取…</p>';
  try {
    let url = '/api/history?token=' + encodeURIComponent(token) +
              '&scope=' + historyScope + '&limit=50';
    if (historyPeer) url += '&peer=' + encodeURIComponent(historyPeer);
    const resp = await fetch(url);
    const data = await resp.json();
    if (!data.ok) { box.innerHTML = `<p class="history-empty">${esc(data.error || '读取失败')}</p>`; return; }
    const list = data.messages || [];
    if (!list.length) {
      box.innerHTML = '<p class="history-empty">暂无历史消息，发几条消息后再来看看。</p>';
      return;
    }
    box.innerHTML = list.map(m => {
      const withWho = m.private ? (m.sender === username ? m.target : m.sender) : '';
      const tag = withWho ? `<em>与 ${esc(withWho)}</em>` : '';
      return `
      <div class="history-item">
        <div class="history-meta"><b>${esc(m.sender)}</b>${tag}<span>${esc(m.time || '')}</span></div>
        <div class="history-content">${esc(m.content)}</div>
      </div>`;
    }).join('');
  } catch (err) {
    box.innerHTML = '<p class="history-empty">网络异常：' + esc(err.message) + '</p>';
  }
}
function closeHistory() { $('history-drawer').hidden = true; }

/* ---------- 网络 ---------- */
function connectSSE() {
  if (source) source.close();
  source = new EventSource('/api/events?token=' + encodeURIComponent(token));
  source.onmessage = (e) => {
    let m;
    try { m = JSON.parse(e.data); } catch (_) { return; }
    handleEvent(m);
  };
  source.onerror = () => setStatus(false, '正在重连…');
}
function handleEvent(m) {
  switch (m.type) {
    case 'login_ok':
      users = m.users || []; renderUsers();
      addSystem(`登录成功，欢迎 ${m.username} 🎉`, 'all');
      break;
    case 'notice': addSystem(m.content, 'all'); break;
    case 'user_list': users = m.users || []; renderUsers(); break;
    case 'msg': addMessage(m); break;
    case 'file_offer':
      addSystem(`${m.sender} 发来文件「${m.filename}」，正在接收…`, convKeyOf(m));
      break;
    case 'file_ready': addMessage(m); break;
    case 'file_cancel': addSystem(`文件传输取消：${m.reason || '未知原因'}`); break;
    case 'disconnected': setStatus(false, '连接中断'); addSystem(m.content); break;
    case 'reconnected': setStatus(true, '已连接'); addSystem(m.content); break;
    case 'error': toast(m.content); break;
    case 'pong': break;
    default: break;
  }
}
async function sendMessage() {
  let content = $('input').value.trim();
  if (!content) return;
  // 支持命令行式私聊指令：/w 张三 你好
  if (content.startsWith('/w ')) {
    const parts = content.slice(3).split(/\s+/);
    if (parts.length >= 2) {
      selectTarget(parts[0]);
      content = parts.slice(1).join(' ');
    }
  } else if (content === '/all') {
    selectAll(); $('input').value = ''; return;
  }
  const resp = await fetch('/api/send?token=' + encodeURIComponent(token), {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({content, target})
  }).catch(() => null);
  if (!resp) { toast('网络异常，消息未发出'); return; }
  const data = await resp.json();
  if (data.ok) $('input').value = '';
  else toast(data.error || '发送失败');
  $('input').focus();
}
function uploadFile(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  fd.append('target', target);
  $('progress-box').hidden = false;
  $('progress-label').textContent = '正在发送 ' + file.name;
  $('progress-bar').style.width = '0%';
  $('progress-pct').textContent = '0%';

  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/upload?token=' + encodeURIComponent(token));
  xhr.upload.onprogress = (e) => {
    if (!e.lengthComputable) return;
    const p = Math.round(e.loaded / e.total * 100);
    $('progress-bar').style.width = p + '%';
    $('progress-pct').textContent = p + '%';
  };
  xhr.onload = () => {
    setTimeout(() => { $('progress-box').hidden = true; }, 700);
    let data = {};
    try { data = JSON.parse(xhr.responseText); } catch (_) {}
    if (data.ok) addSystem(`文件「${data.filename}」已发送（${fmtSize(data.size)}）`);
    else toast(data.error || '文件发送失败');
  };
  xhr.onerror = () => { $('progress-box').hidden = true; toast('上传失败'); };
  xhr.send(fd);
}

/* ---------- 登录 / 退出 ---------- */
$('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const btn = $('login-btn');
  btn.disabled = true; btn.textContent = '连接中…';
  $('login-error').textContent = '';
  const body = {
    username: $('login-user').value.trim(),
    host: $('login-host').value.trim(),
    port: Number($('login-port').value)
  };
  try {
    const resp = await fetch('/api/login', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body)
    });
    const data = await resp.json();
    if (!data.ok) { $('login-error').textContent = data.error || '登录失败'; return; }
    token = data.token; username = data.username;
    $('me-name').textContent = username;
    $('login-screen').hidden = true;
    $('app').hidden = false;
    selectAll();
    setStatus(true, '已连接');
    connectSSE();
    $('input').focus();
  } catch (err) {
    const msg = (err && err.message) || '';
    if (/failed to fetch|networkerror|load failed/i.test(msg)) {
      $('login-error').innerHTML = '连接不上聊天服务。请确认：① 用最新的网址重新打开本页面；② 服务窗口没有关闭；③ 局域网模式下手机和电脑连同一个 WiFi。';
    } else {
      $('login-error').textContent = '无法连接网页服务：' + msg;
    }
  } finally {
    btn.disabled = false; btn.textContent = '进入聊天室';
  }
});

$('logout-btn').addEventListener('click', async () => {
  if (source) { source.close(); source = null; }
  if (token) await fetch('/api/logout?token=' + encodeURIComponent(token), {method: 'POST'}).catch(() => {});
  token = null; users = []; target = 'all'; historyPeer = null;
  conversations.clear();
  closeHistory();
  $('app').hidden = true; $('login-screen').hidden = false;
});
window.addEventListener('beforeunload', () => {
  if (token) fetch('/api/logout?token=' + encodeURIComponent(token),
                  {method: 'POST', keepalive: true}).catch(() => {});
});

/* ---------- 手机端：会话列表抽屉 ---------- */
function openSidebar() {
  $('sidebar').classList.add('open');
  $('sidebar-mask').hidden = false;
}
function closeSidebar() {
  $('sidebar').classList.remove('open');
  $('sidebar-mask').hidden = true;
}

/* ---------- 交互绑定 ---------- */
$('menu-btn').addEventListener('click', openSidebar);
$('sidebar-close').addEventListener('click', closeSidebar);
$('sidebar-mask').addEventListener('click', closeSidebar);
$('send-btn').addEventListener('click', sendMessage);
$('input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
});
$('room-all').addEventListener('click', selectAll);
$('ask-ai-btn').addEventListener('click', () => selectTarget(AI_NAME));
$('history-btn').addEventListener('click', () => {
  closeSidebar();
  if (target !== 'all') openHistory('user', target);
  else openHistory('all', null);
});
$('history-close').addEventListener('click', closeHistory);
$('history-mask').addEventListener('click', closeHistory);
$('tab-all').addEventListener('click', () => openHistory('all', null));
$('tab-private').addEventListener('click', () => openHistory('user', target !== 'all' ? target : null));
$('file-btn').addEventListener('click', () => $('file-input').click());
$('file-input').addEventListener('change', (e) => {
  uploadFile(e.target.files[0]);
  e.target.value = '';
});
$('emoji-btn').addEventListener('click', () => {
  const panel = $('emoji-panel');
  if (!panel.dataset.ready) {
    panel.innerHTML = EMOJIS.map(x => `<button type="button">${x}</button>`).join('');
    panel.querySelectorAll('button').forEach(b => b.onclick = () => {
      const input = $('input');
      input.value += b.textContent;
      input.focus();
    });
    panel.dataset.ready = '1';
  }
  panel.hidden = !panel.hidden;
});
document.addEventListener('click', (e) => {
  const panel = $('emoji-panel');
  if (!panel.hidden && !panel.contains(e.target) && e.target.id !== 'emoji-btn') panel.hidden = true;
});

/* ---------- 自动填充服务端地址（用户只需填昵称） ---------- */
(async () => {
  try {
    const resp = await fetch('/api/config');
    const data = await resp.json();
    if (!data.ok) return;
    const params = new URLSearchParams(location.search);
    const pageHost = location.hostname;
    const hostFromPage = data.force_config
      ? data.chat_host
      : ((pageHost && pageHost !== '127.0.0.1' && pageHost !== 'localhost')
         ? pageHost : data.chat_host);
    $('login-host').value = params.get('host') || hostFromPage;
    $('login-port').value = params.get('chatPort') || data.chat_port;
  } catch (_) {
    // 网桥暂不可用时保留输入框里的默认值
  }
})();

/* ---------- 主题切换 ---------- */
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $('theme-btn').textContent = theme === 'dark' ? '☀' : '☾';
  localStorage.setItem('chat-theme', theme);
}
applyTheme(localStorage.getItem('chat-theme') || 'light');
$('theme-btn').addEventListener('click', () => {
  applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
});
