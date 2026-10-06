#!/usr/bin/env node
// paper-search 共享 CDP 客户端 (自包含, 不依赖其它技能)
export const PORT = process.env.CDP_PORT || 9222;

export async function browserWs(timeoutMs = Number(process.env.CDP_WAIT_MS || 6000)) {
  const deadline = Date.now() + timeoutMs;
  let warned = false;
  while (Date.now() < deadline) {
    try {
      const j = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json();
      if (j.webSocketDebuggerUrl) return j.webSocketDebuggerUrl;
    } catch { /* 未就绪 */ }
    if (!warned) {
      console.error(`[cdp] 等待 CDP 端口 ${PORT}（最多 ${timeoutMs}ms）…若浏览器未启动，请先运行 start-edge.cmd`);
      warned = true;
    }
    await new Promise(r => setTimeout(r, 300));
  }
  throw new Error(`CDP 端口 ${PORT} 不可用（等待 ${timeoutMs}ms 超时）: 请先运行 start-edge.cmd；`
    + `启动方式见 SKILL.md（须用 Start-Process cmd /c 包一层）。可用 CDP_WAIT_MS 调整等待时间。`);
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
        if (fns) for (const fn of fns) { try { fn(m.params, m.sessionId); } catch { /* ignore */ } }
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

export const connectBrowser = async () => connect(await browserWs());

export async function newPage(client, url = 'about:blank') {
  const { targetId } = await client.send('Target.createTarget', { url });
  const { sessionId } = await client.send('Target.attachToTarget', { targetId, flatten: true });
  await client.send('Page.enable', {}, sessionId);
  return { targetId, sessionId };
}

export const sleep = ms => new Promise(r => setTimeout(r, ms));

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
