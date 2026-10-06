// 网络层抓取 PDF 二进制 (关键: Fetch 域拦截发生在 PDF 查看器之前)
// 用法: node getpdf.mjs <pdfUrl> <outPath> [--wait 45000]
// 说明: 直接把它当成"浏览器下载按钮"用。适用于 Cloudflare / Elsevier CRA 挑战后的签名直链,
//       这些直链用 Node/python 裸请求只会拿到 "Security verification" HTML 挑战页。
import { writeFileSync } from 'node:fs';
import { connectBrowser, newPage, parseArgs, sleep } from './cdp-lib.mjs';

const { pos, opts } = parseArgs(process.argv.slice(2));
const [pdfUrl, outPath] = pos;
if (!pdfUrl || !outPath) { console.error('用法: node getpdf.mjs <pdfUrl> <outPath> [--wait 45000]'); process.exit(2); }
const totalWait = Number(opts.wait || 45000);

const client = await connectBrowser();
const { targetId, sessionId } = await newPage(client);

let saved = false, sawPdf = false;
client.on('Fetch.requestPaused', async (p, sid) => {
  const url = p.request ? p.request.url : '';
  if (p.responseStatusCode) {
    try {
      const body = await client.send('Fetch.getResponseBody', { requestId: p.requestId }, sid);
      const buf = body.base64Encoded ? Buffer.from(body.body, 'base64') : Buffer.from(body.body, 'utf8');
      if (buf.subarray(0, 4).toString('latin1') === '%PDF') {
        writeFileSync(outPath, buf);
        saved = true;
        console.error(`[getpdf] 捕获 PDF ${buf.length} bytes -> ${outPath}`);
        try {
          await client.send('Fetch.fulfillRequest', {
            requestId: p.requestId, responseCode: 200,
            responseHeaders: [
              { name: 'Content-Type', value: 'application/pdf' },
              { name: 'Content-Disposition', value: 'attachment; filename="paper.pdf"' }
            ],
            body: body.body, base64Encoded: body.base64Encoded
          }, sid);
        } catch { /* viewer 已接管时忽略 */ }
        return;
      }
      if (/pdf|pdfft|sciencedirectassets/i.test(url)) {
        console.error(`[getpdf] 跳过非 PDF 响应 (${buf.length}B, magic=${JSON.stringify(buf.subarray(0, 5).toString('latin1'))}): ${url.slice(0, 90)}`);
        sawPdf = true;
      }
    } catch { /* 响应体可能已淘汰 */ }
    await client.send('Fetch.continueResponse', { requestId: p.requestId }, sid)
      .catch(() => client.send('Fetch.continueRequest', { requestId: p.requestId }, sid).catch(() => { }));
    return;
  }
  await client.send('Fetch.continueRequest', { requestId: p.requestId }, sid).catch(() => { });
});

await client.send('Fetch.enable', { patterns: [{ urlPattern: '*', requestStage: 'Response' }] }, sessionId);
await client.send('Page.navigate', { url: pdfUrl }, sessionId).catch(e => console.error('[getpdf] 导航异常: ' + e.message));

for (let i = 0; i < Math.ceil(totalWait / 250) && !saved; i++) await sleep(250);
await client.send('Target.closeTarget', { targetId }).catch(() => { });

if (saved) { console.log(JSON.stringify({ ok: true, outPath })); process.exit(0); }
console.error(sawPdf
  ? '[getpdf] 只看到 HTML 挑战页, 没有 PDF。可能 md5/token 已过期: 重新运行 probe-article.mjs 取新直链'
  : '[getpdf] 未捕获任何 PDF 相关响应。检查 URL 或等待时间 (--wait)');
process.exit(1);
