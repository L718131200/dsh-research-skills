#!/usr/bin/env node
// 共享零依赖 CDP 客户端 (Node 18+, 依赖内置 fetch + WebSocket)
// 常驻 Edge 需先以 --remote-debugging-port=<PORT> 启动
export const PORT = process.env.CDP_PORT || 9222;

export async function browserWs(timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const j = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json();
      if (j.webSocketDebuggerUrl) return j.webSocketDebuggerUrl;
    } catch { /* 未就绪, 重试 */ }
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error(`CDP 端口 ${PORT} 不可用: 请先运行 start-edge.cmd 启动带调试端口的浏览器`);
}

export class Client {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map(); this.listeners = new Map();
    ws.addEventListener('message', ev => {
      let m; try { m = JSON.parse(ev.data); } catch { return; }
      if (m.id && this.pending.has(m.id)) {
        const { resolve, reject } = this.pending.get(m.id);
        this.pending.delete(m.id);
        m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result);
      } else if (m.method) {
        const fns = this.listeners.get(m.method);
        if (fns) for (const fn of fns) { try { fn(m.params, m.sessionId); } catch { /* 事件回调不抛出 */ } }
      }
    });
  }
  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }
  send(method, params = {}, sessionId, timeoutMs = 90000) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      const p = { id, method, params };
      if (sessionId) p.sessionId = sessionId;
      this.ws.send(JSON.stringify(p));
      setTimeout(() => {
        if (this.pending.has(id)) { this.pending.delete(id); reject(new Error('CDP 超时: ' + method)); }
      }, timeoutMs);
    });
  }
}

export function connect(url) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(url);
    ws.addEventListener('open', () => resolve(new Client(ws)));
    ws.addEventListener('error', () => reject(new Error('WebSocket 连接失败: ' + url)));
  });
}

export async function connectBrowser() {
  return connect(await browserWs());
}

/** 新建标签页并 attach, 返回 { targetId, sessionId } */
export async function newPage(client, url = 'about:blank') {
  const { targetId } = await client.send('Target.createTarget', { url });
  const { sessionId } = await client.send('Target.attachToTarget', { targetId, flatten: true });
  await client.send('Page.enable', {}, sessionId);
  return { targetId, sessionId };
}

/** 打开页面并等待, 返回 { client, targetId, sessionId, result } */
export async function openAndEval(url, expression, waitMs = 9000) {
  const client = await connectBrowser();
  const { targetId, sessionId } = await newPage(client);
  await client.send('Page.navigate', { url }, sessionId);
  await sleep(waitMs);
  const r = await client.send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }, sessionId);
  return { client, targetId, sessionId, value: r.result ? r.result.value : null };
}

export const sleep = ms => new Promise(r => setTimeout(r, ms));

/** 解析命令行: 位置参数进 pos, --key value 进 opts */
export function parseArgs(argv) {
  const pos = [], opts = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i].startsWith('--')) {
      const k = argv[i].slice(2);
      opts[k] = (argv[i + 1] && !argv[i + 1].startsWith('--')) ? argv[++i] : true;
    } else pos.push(argv[i]);
  }
  return { pos, opts };
}

/** 页面内正文提取启发式 (返回 JS 表达式字符串) */
export const READABLE_EXPR = `(() => {
  const score = el => {
    if (!el || !el.innerText) return 0;
    const t = el.innerText;
    const links = el.querySelectorAll('a').length;
    return t.length - links * 30;
  };
  const cands = [...document.querySelectorAll('article, main, [role="main"], .post, .content, .article, #content, .markdown-body, div')];
  let best = document.body, bestScore = 0;
  for (const el of cands) {
    const s = score(el);
    if (s > bestScore) { bestScore = s; best = el; }
  }
  const text = (best ? best.innerText : '').trim();
  return { title: document.title, url: location.href, length: text.length, text };
})()`;
