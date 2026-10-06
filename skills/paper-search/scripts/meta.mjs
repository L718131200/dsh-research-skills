#!/usr/bin/env node
// 学术元数据速查 (纯 HTTP, 不需要浏览器, 秒级返回)
// 用法:
//   node meta.mjs "<标题或关键词>" [--limit 10] [--source openalex|crossref|s2|all]
//   node meta.mjs --doi "10.1016/j.jtte.2026.04.001"
// 用途: 先用它快速拿到 DOI / 被引数 / 开放获取 PDF 链接; 只有拿不到全文时才动用浏览器链路。
import { existsSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

// Semantic Scholar API key：环境变量优先，其次约定文件（与 lit-review/scripts/lit_search.py 的 s2_key() 同一约定）。
// 未配置时 s2 源会恒返 429，故 source=all 时默认跳过它，避免把"限速失败"当成"该源没数据"。
function s2Key() {
  for (const n of ['SEMANTIC_SCHOLAR_API_KEY', 'S2_API_KEY']) {
    const v = process.env[n];
    if (v && v.trim()) return v.trim();
  }
  const cands = [process.env.S2_KEY_FILE, join(homedir(), '.dsh', '.keys', 's2-api-key.txt')];
  for (const p of cands) {
    if (!p) continue;
    try {
      if (existsSync(p)) { const v = readFileSync(p, 'utf8').trim(); if (v) return v; }
    } catch { /* 读不到就当没配 */ }
  }
  return null;
}
const S2_KEY = s2Key();

const args = process.argv.slice(2);
const opts = {}; const pos = [];
for (let i = 0; i < args.length; i++) {
  if (args[i].startsWith('--')) { const k = args[i].slice(2); opts[k] = (args[i + 1] && !args[i + 1].startsWith('--')) ? args[++i] : true; }
  else pos.push(args[i]);
}
const query = pos.join(' ');
const doi = opts.doi;
if (!query && !doi) { console.error('用法: node meta.mjs "<关键词>" | --doi "10.xxxx/yyy" [--source openalex|crossref|s2|all]'); process.exit(2); }
const limit = Number(opts.limit || 8);
const source = opts.source || 'all';
const UA = { 'User-Agent': 'paper-search-skill/1.0 (research use; contact: local)' };

// OpenAlex 返回完整 URL（https://doi.org/...），Crossref 返回裸 DOI。
// 统一成裸 DOI，否则 meta.mjs 与 lit-review 的 lit_search.py 结果无法互相去重。
const bareDoi = d => (d ? String(d).split('doi.org/').pop().toLowerCase() : null);

// 429/5xx 是限速或上游抖动，不应被当成"该源不可用"：退避重试 2 次。
async function j(url, extraHeaders = {}) {
  let lastErr;
  for (let attempt = 0; attempt <= 2; attempt++) {
    if (attempt) await new Promise(r => setTimeout(r, 1200 * attempt));
    let r;
    try {
      r = await fetch(url, { headers: { ...UA, ...extraHeaders } });
    } catch (e) { lastErr = e; continue; }
    if (r.ok) return r.json();
    lastErr = new Error('HTTP ' + r.status);
    if (r.status !== 429 && r.status < 500) break;
  }
  throw lastErr;
}

async function openalex() {
  const url = doi
    ? `https://api.openalex.org/works/doi:${encodeURIComponent(doi)}`
    : `https://api.openalex.org/works?search=${encodeURIComponent(query)}&per-page=${limit}`;
  const d = await j(url);
  const items = doi ? [d] : (d.results || []);
  return items.map(w => ({
    source: 'openalex', title: w.title, year: w.publication_year, doi: bareDoi(w.doi),
    cited: w.cited_by_count, oa: w.open_access ? w.open_access.oa_url : null,
    venue: w.primary_location && w.primary_location.source ? w.primary_location.source.display_name : null,
    authors: (w.authorships || []).slice(0, 3).map(a => a.author && a.author.display_name).filter(Boolean)
  }));
}

async function crossref() {
  const url = doi
    ? `https://api.crossref.org/works/${encodeURIComponent(doi)}`
    : `https://api.crossref.org/works?query=${encodeURIComponent(query)}&rows=${limit}`;
  const d = await j(url);
  const items = doi ? [d.message] : (d.message && d.message.items) || [];
  return items.map(w => ({
    source: 'crossref', title: (w.title || [])[0], year: (w.issued && w.issued['date-parts'] && w.issued['date-parts'][0] || [])[0],
    doi: bareDoi(w.DOI), cited: w['is-referenced-by-count'],
    venue: (w['container-title'] || [])[0], publisher: w.publisher,
    authors: (w.author || []).slice(0, 3).map(a => [a.given, a.family].filter(Boolean).join(' '))
  }));
}

async function s2() {
  const base = 'https://api.semanticscholar.org/graph/v1/paper/';
  const fields = 'title,year,citationCount,externalIds,openAccessPdf,venue,authors';
  const url = doi
    ? `${base}DOI:${encodeURIComponent(doi)}?fields=${fields}`
    : `${base}search?query=${encodeURIComponent(query)}&limit=${limit}&fields=${fields}`;
  const d = await j(url, S2_KEY ? { 'x-api-key': S2_KEY } : {});
  const items = doi ? [d] : (d.data || []);
  return items.map(w => ({
    source: 's2', title: w.title, year: w.year, doi: w.externalIds && w.externalIds.DOI,
    cited: w.citationCount, oa: w.openAccessPdf ? w.openAccessPdf.url : null,
    venue: w.venue, authors: (w.authors || []).slice(0, 3).map(a => a.name)
  }));
}

const ALL_SOURCES = [['openalex', openalex], ['crossref', crossref], ['s2', s2]];
const skipped = (source === 'all' && !S2_KEY) ? ['s2'] : [];
const jobs = source === 'all'
  ? ALL_SOURCES.filter(([name]) => !skipped.includes(name))
  : [[source, { openalex, crossref, s2 }[source]]];
if (jobs.some(([, f]) => !f)) { console.error('未知 source: ' + source); process.exit(2); }

const out = {};
for (const [name, fn] of jobs) {
  try { out[name] = await fn(); }
  catch (e) { out[name] = { error: e.message }; }
}
// 让"部分源没跑/跑挂"显式可见，避免把降级结果当成完整结果。
out._sources = {
  requested: source,
  ran: jobs.map(([n]) => n),
  skippedNoKey: skipped,
  failed: jobs.filter(([n]) => out[n] && out[n].error).map(([n]) => `${n}: ${out[n].error}`)
};
console.log(JSON.stringify(out, null, 2));
