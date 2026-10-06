// 文章页勘查: 找出全文 PDF 直链 + 导出会话 Cookie
// 用法: node probe-article.mjs <articleUrl> [--out probe.json]
import { writeFileSync } from 'node:fs';
import { connectBrowser, newPage, parseArgs, sleep } from './cdp-lib.mjs';

/** 等页面真正就绪（readyState=complete 且正文长度连续两次不变），最多等 maxMs。
 *  替代原先写死的 sleep(11000)：正常页面 1–2 秒即可继续，实测每次省约 9 秒。 */
async function waitForReady(client, sessionId, maxMs = 11000) {
  const deadline = Date.now() + maxMs;
  let last = -1, stable = 0;
  while (Date.now() < deadline) {
    let st = null;
    try {
      const r = await client.send('Runtime.evaluate', {
        expression: '({rs: document.readyState, len: document.body ? document.body.innerText.length : 0})',
        returnByValue: true,
      }, sessionId);
      st = r.result && r.result.value;
    } catch { /* 导航中，忽略 */ }
    if (st) {
      if (st.rs === 'complete' && st.len > 0 && st.len === last) {
        if (++stable >= 2) return true;
      } else stable = 0;
      last = st.len;
    }
    await sleep(400);
  }
  return false;
}

const { pos, opts } = parseArgs(process.argv.slice(2));
const articleUrl = pos[0];
if (!articleUrl) { console.error('用法: node probe-article.mjs <articleUrl> [--out probe.json]'); process.exit(2); }

const client = await connectBrowser();
const { targetId, sessionId } = await newPage(client);
await client.send('Network.enable', {}, sessionId);
await client.send('Page.navigate', { url: articleUrl }, sessionId);
await waitForReady(client, sessionId, 11000);

const probe = await client.send('Runtime.evaluate', {
  expression: `(() => {
    const anchors = [...document.querySelectorAll('a[href]')].map(a => ({
      text: (a.innerText || a.textContent || '').replace(/\\s+/g,' ').trim().slice(0, 120), href: a.href
    }));
    const pdfLinks = [...new Set(anchors.filter(a =>
      /pdfft|\\.pdf(\\?|$)|stampPDF|getPDF|fulltext|download/i.test(a.href) &&
      !/\\.css|\\.js|images?\\//i.test(a.href)
    ).map(a => a.href))];
    return {
      title: document.title, href: location.href,
      userAgent: navigator.userAgent,
      textLen: document.body ? document.body.innerText.length : 0,
      pdfLinks, anchors: anchors.slice(0, 120)
    };
  })()`, returnByValue: true
}, sessionId);

let cookies = [];
try {
  const ck = await client.send('Network.getCookies', { urls: [new URL(articleUrl).origin] }, sessionId);
  cookies = (ck.cookies || []).map(c => ({ name: c.name, value: c.value, domain: c.domain, path: c.path, secure: c.secure }));
} catch { /* 某些站点无 cookie 权限 */ }

// ScienceDirect 会把 "Recommended articles" 的 pdfft 链接一并渲染进页面
// （实测某文章页返回 18 条，仅 1 条属于本文）—— 用当前页 PII 收窄 pdfLinks，
// 越界的那批另存 otherPdfLinks，避免调用方误取到别的论文。
const page = probe.result.value;
const piiSeg = String(page.href || '').split('/pii/');
const pii = piiSeg.length > 1 ? piiSeg[1].split('/')[0].split('?')[0] : null;
page.pii = pii;
page.otherPdfLinks = pii ? page.pdfLinks.filter(u => !u.includes(pii)) : [];
if (pii) page.pdfLinks = page.pdfLinks.filter(u => u.includes(pii));

const out = { articleUrl, page, cookies };
if (opts.out) { writeFileSync(opts.out, JSON.stringify(out, null, 2), 'utf8'); }
console.log(JSON.stringify({ title: out.page.title, href: out.page.href, pii: out.page.pii, pdfLinks: out.page.pdfLinks, otherPdfLinkCount: out.page.otherPdfLinks.length, cookieCount: cookies.length, out: opts.out || null }, null, 2));
await client.send('Target.closeTarget', { targetId });
process.exit(0);
