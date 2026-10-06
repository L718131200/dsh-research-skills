#!/usr/bin/env node
// 在真实浏览器里打开 URL 并提取结构化内容 (可过 Cloudflare / JS 挑战 / 需登录态页面)
// 用法:
//   node fetch-page.mjs <url> [--wait 9000] [--filter 正则] [--readable] [--max 20000]
// 输出: JSON (title / finalUrl / textLen / challenge / text / links)
import { connectBrowser, newPage, parseArgs, sleep, READABLE_EXPR } from './cdp-lib.mjs';

const { pos, opts } = parseArgs(process.argv.slice(2));
const url = pos[0];
if (!url) { console.error('用法: node fetch-page.mjs <url> [--wait 9000] [--filter 正则] [--readable] [--max 20000]'); process.exit(2); }
const waitMs = Number(opts.wait || 9000);
const max = Number(opts.max || 20000);

const client = await connectBrowser();
const { targetId, sessionId } = await newPage(client);
await client.send('Page.navigate', { url }, sessionId);
await sleep(waitMs);

const expr = opts.readable ? READABLE_EXPR : `(() => {
  const links = [...document.querySelectorAll('a[href]')].map(a => ({
    t: (a.innerText || a.textContent || '').replace(/\\s+/g,' ').trim().slice(0, 200), h: a.href
  })).filter(x => x.t.length > 1);
  const txt = document.body ? document.body.innerText : '';
  return {
    title: document.title, url: location.href, textLen: txt.length, text: txt,
    links,
    challenge: /just a moment|security verification|unusual traffic|正在进行安全验证|checking your browser/i.test(document.documentElement.innerHTML)
  };
})()`;

const r = await client.send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true }, sessionId);
const v = r.result.value || {};
const filter = opts.filter ? new RegExp(opts.filter, 'i') : null;

const out = {
  url, finalUrl: v.url || v.href, title: v.title,
  textLen: v.length !== undefined ? v.length : v.textLen,
  challenge: v.challenge === undefined ? false : v.challenge,
  text: String(v.text || '').slice(0, max)
};
if (v.links) out.links = v.links.filter(l => !filter || filter.test(l.h) || filter.test(l.t));

console.log(JSON.stringify(out, null, 2));
await client.send('Target.closeTarget', { targetId });
process.exit(0);
