/* 前端会话隔离测试：用最小 DOM 模拟运行真实的 app.js */
const fs = require('fs');
const vm = require('vm');
const path = require('path');

function makeEl() {
  return {
    _children: [], _text: '', innerHTML: '', hidden: false, value: '',
    scrollTop: 0, scrollHeight: 0, style: {}, dataset: {},
    classList: {add(){}, remove(){}, toggle(){}, contains(){return false;}},
    addEventListener(){}, focus(){},
    appendChild(n){ this._children.push(n); return n; },
    replaceChildren(){ this._children = []; },
    querySelector(){ return null; },
    querySelectorAll(){ return []; },
    set textContent(v){ this._text = String(v); },
    get textContent(){ return this._text; }
  };
}

const els = {};
const sandbox = {
  console,
  URLSearchParams,
  document: {
    documentElement: makeEl(),
    getElementById(id){ if (!els[id]) els[id] = makeEl(); return els[id]; },
    createElement(){ return makeEl(); },
    addEventListener(){}
  },
  window: {addEventListener(){}},
  localStorage: {getItem(){ return null; }, setItem(){}},
  location: {hostname: '127.0.0.1', search: ''},
  fetch(){ return Promise.resolve({json: () => Promise.resolve({ok: false})}); },
  EventSource: function(){ this.close = () => {}; }
};
sandbox.globalThis = sandbox;

const file = path.join(__dirname, 'static', 'app.js');
const code = fs.readFileSync(file, 'utf8') + `
globalThis.__t = {
  setUser(u){ username = u; }, setUsers(u){ users = u; },
  selectAll, selectTarget, addMessage, conv,
  text(){ return $('messages')._children.map(n => n.innerHTML).join('\\n'); },
  unread(name){ return conv(name).unread; }
};`;
vm.createContext(sandbox);
vm.runInContext(code, sandbox);
const t = sandbox.__t;

let passed = 0;
function check(cond, label){
  if (!cond) throw new Error(label);
  passed++; console.log('  [OK] ' + label);
}

t.setUser('甲');
t.setUsers(['甲','乙','丙','AI助手']);
t.selectAll();

console.log('\n[1] 私聊不会渲染到群聊大厅');
t.addMessage({type:'msg', sender:'乙', target:'甲', private:true, content:'甲乙秘密'});
check(!t.text().includes('甲乙秘密'), '群聊大厅看不到甲-乙私聊');

console.log('\n[2] 切到对应会话能看到自己的私聊');
t.selectTarget('乙');
check(t.text().includes('甲乙秘密'), '与乙的会话能看到这条私聊');

console.log('\n[3] 别人的私聊不会串进当前会话');
t.addMessage({type:'msg', sender:'丙', target:'甲', private:true, content:'甲丙秘密'});
check(!t.text().includes('甲丙秘密'), '与乙的会话看不到甲-丙私聊');
check(t.unread('丙') === 1, '丙会话出现未读提示');

console.log('\n[4] 切到丙会话只看得到丙的对话');
t.selectTarget('丙');
check(t.text().includes('甲丙秘密'), '与丙的会话看得到甲-丙私聊');
check(!t.text().includes('甲乙秘密'), '与丙的会话看不到甲-乙私聊');

console.log('\n[5] 群聊消息只进群聊会话');
t.addMessage({type:'msg', sender:'乙', target:'all', private:false, content:'公开消息'});
check(!t.text().includes('公开消息'), '私聊会话里看不到群聊消息');
t.selectAll();
check(t.text().includes('公开消息'), '群聊大厅能看到群聊消息');
check(!t.text().includes('秘密'), '群聊大厅始终没有私聊内容');

console.log('\n前端会话隔离 ' + passed + ' 项检查通过。');
