#!/usr/bin/env node
// 精确关闭由 start-edge.cmd 启动的调试浏览器。
// 用法: node stop-edge.mjs            （关闭 CDP_PORT 指定的实例，默认 9222）
//
// 为什么需要它：本环境实测 `Stop-Process -Id <pid> -Force` 与 `taskkill /F /PID <pid>`
// 对调试实例**全部失败并报 "Access is denied"**（是假清理——命令返回了，进程还在）。
// 而 CDP 的 Browser.close 实测可把调试实例完整关掉（8 个进程 → 0、端口释放），
// 且**不影响用户自己的其它 Edge 窗口**。
import { browserWs, connect, parseArgs } from './cdp-lib.mjs';

const { opts } = parseArgs(process.argv.slice(2));
const waitMs = Number(opts.wait || 2000);

try {
  const wsUrl = await browserWs(waitMs);
  const client = await connect(wsUrl);
  await client.send('Browser.close');
  console.log(JSON.stringify({ ok: true, closed: true, note: 'Browser.close 已发送' }));
  setTimeout(() => process.exit(0), 800);
} catch (e) {
  console.error('[stop-edge] 未能关闭：' + e.message);
  console.error('  端口未监听通常表示调试浏览器本来就没在跑；用户自己的 Edge 不受影响。');
  process.exit(1);
}
