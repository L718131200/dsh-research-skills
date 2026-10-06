#!/usr/bin/env node
// 网页截图 (整页或视口), 用于视觉核查 / 需要看渲染结果的场景
// 用法: node shot.mjs <url> <out.png> [--wait 9000] [--full] [--width 1440] [--height 1000] [--scale 1]
import { writeFileSync } from 'node:fs';
import { connectBrowser, newPage, parseArgs, sleep } from './cdp-lib.mjs';

const { pos, opts } = parseArgs(process.argv.slice(2));
const [url, out] = pos;
if (!url || !out) { console.error('用法: node shot.mjs <url> <out.png> [--wait 9000] [--full] [--width 1440] [--scale 1]'); process.exit(2); }

const client = await connectBrowser();
const { targetId, sessionId } = await newPage(client);
await client.send('Emulation.setDeviceMetricsOverride', {
  width: Number(opts.width || 1440), height: Number(opts.height || 1000),
  deviceScaleFactor: Number(opts.scale || 1), mobile: false
}, sessionId);
await client.send('Page.navigate', { url }, sessionId);
await sleep(Number(opts.wait || 9000));

const shot = await client.send('Page.captureScreenshot', {
  format: 'png', captureBeyondViewport: Boolean(opts.full)
}, sessionId);
const buf = Buffer.from(shot.data, 'base64');
writeFileSync(out, buf);
console.error(`[shot] 已保存 ${out} (${buf.length} bytes, full=${Boolean(opts.full)})`);
console.log(JSON.stringify({ ok: true, out, bytes: buf.length }));
await client.send('Target.closeTarget', { targetId });
process.exit(0);
