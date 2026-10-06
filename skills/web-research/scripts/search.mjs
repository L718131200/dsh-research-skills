#!/usr/bin/env node
// 真实浏览器搜索引擎检索 (补充内置 web_search: 支持站内搜索、需登录态、反爬站)
// 用法: node search.mjs "<查询词>" [--engine bing|baidu|ddg|scholar] [--limit 10] [--wait 9000]
// 输出: JSON 数组 [{title, url, snippet}]
import { connectBrowser, newPage, parseArgs, sleep } from './cdp-lib.mjs';

const { pos, opts } = parseArgs(process.argv.slice(2));
const query = pos.join(' ');
if (!query) { console.error('用法: node search.mjs "<查询词>" [--engine bing|baidu|ddg|scholar] [--limit 10]'); process.exit(2); }
const engine = (opts.engine || 'bing').toLowerCase();
const limit = Number(opts.limit || 10);
const waitMs = Number(opts.wait || 9000);

const q = encodeURIComponent(query);
const ENGINES = {
  bing:    { url: `https://www.bing.com/search?q=${q}&setlang=zh-CN`, item: '#b_results > li.b_algo', title: 'h2 a', snip: '.b_caption p, .b_lineclamp2, .b_algoSlug' },
  baidu:   { url: `https://www.baidu.com/s?wd=${q}`,                 item: '#content_left > div[class*="result"], #content_left > div.c-container', title: 'h3 a', snip: '[class*="content-right"], .c-abstract, span.content-right_8Zs40' },
  ddg:     { url: `https://html.duckduckgo.com/html/?q=${q}`,        item: '.result', title: '.result__a', snip: '.result__snippet' },
  scholar: { url: `https://scholar.google.com/scholar?q=${q}`,       item: '.gs_r.gs_or.gs_scl', title: 'h3.gs_rt a', snip: '.gs_rs' }
};
const cfg = ENGINES[engine];
if (!cfg) { console.error('未知引擎: ' + engine + ' 可选: ' + Object.keys(ENGINES).join(', ')); process.exit(2); }

const client = await connectBrowser();
const { targetId, sessionId } = await newPage(client);
await client.send('Page.navigate', { url: cfg.url }, sessionId);
await sleep(waitMs);

const expr = `(() => {
  const items = [...document.querySelectorAll(${JSON.stringify(cfg.item)})];
  const out = [];
  for (const it of items) {
    const a = it.querySelector(${JSON.stringify(cfg.title)});
    if (!a) continue;
    const s = it.querySelector(${JSON.stringify(cfg.snip)});
    out.push({
      title: (a.innerText || a.textContent || '').replace(/\\s+/g,' ').trim().slice(0, 200),
      url: a.href,
      snippet: s ? (s.innerText || s.textContent || '').replace(/\\s+/g,' ').trim().slice(0, 300) : ''
    });
    if (out.length >= ${limit}) break;
  }
  return {
    count: out.length,
    pageTitle: document.title,
    challenge: /just a moment|unusual traffic|安全验证|人机验证/i.test(document.documentElement.innerHTML),
    results: out
  };
})()`;

const r = await client.send('Runtime.evaluate', { expression: expr, returnByValue: true }, sessionId);
const v = r.result.value || { count: 0, results: [] };
if (v.challenge) console.error('[search] 警告: 该引擎返回了人机验证页, 结果可能为空。可换 --engine 或先在 Edge 窗口里手动过一次验证。');
console.error(`[search] 引擎=${engine} 命中=${v.count} 页面标题=${v.pageTitle || ''}`);
console.log(JSON.stringify(v.results, null, 2));
await client.send('Target.closeTarget', { targetId });
process.exit(0);
