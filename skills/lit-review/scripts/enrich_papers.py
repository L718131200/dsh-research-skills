#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""enrich_papers.py —— 用 OpenAlex 的成熟计量字段富化检索结果（批量、只读、可重复）。

为什么需要它
------------
`lit_search.py` 最初抓的字段只有 title/作者/年份/期刊/DOI/被引/摘要，于是排序只能靠
**自造的近似**（`log10(被引)` 当"经典性"、`被引/年龄` 当"被引速度"、正则猜"综述"）。
而 OpenAlex **本来就有**成熟字段，只是当时没取：

    fwci                            领域加权引文影响力（Field-Weighted Citation Impact）
    citation_normalized_percentile  归一化百分位 + is_in_top_1_percent / is_in_top_10_percent
    cited_by_percentile_year        同年代百分位 {min,max}
    counts_by_year                  逐年被引（真实趋势，胜过年均近似）
    is_retracted                    ★ 撤稿标记 —— 不过滤会引用到已撤稿文献
    type                            article / review / paratext（胜过用正则猜"综述"）
    primary_topic / topics          领域标签（可用于领域归一，也便于建知识网络）
    is_oa / best_oa_location        开放获取与全文直链

方法学依据（2026-10-05 调研）
------------------------------
Thelwall & Jiang (2025, JASIST, arXiv:2502.18427) 用 97,816 篇 REF2021 文章、以专家评审分为金标准
比较了原始被引、NCS（领域+年份归一）、NLCS：**原始被引至少和几乎所有归一化指标一样好，单年更好**；
且 "field normalisation seems ineffective"。⇒ 本脚本**不改变**按被引排序的主逻辑，
只把归一化指标作为**并排展示的补充证据**，并把 `is_retracted` 作为**硬过滤**。

用法
----
  python enrich_papers.py 首轮.json --out 首轮-enriched.json
  python enrich_papers.py 首轮.json --limit 200 --out x.json     # 只富化被引最高的 200 篇
  python enrich_papers.py 首轮.json --out x.json --drop-retracted  # 直接剔除撤稿

之后 `rank_papers.py` 会自动识别这些字段（过滤撤稿、用真实 type 判综述、展示 fwci/百分位）。
"""
import argparse
import json
import os
import sys

# 控制台统一 UTF-8（2026-10-06 缺陷 #6）：本机默认代码页 cp936，会把中文打成乱码，
# 并把 cp936 无法表示的字符（如 CO₂ 的下标 ₂）退化成字面量 \\uXXXX。PRISMA 数字链走的就是 stderr。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.openalex.org/works"
# ⚠️ 字段名必须在 select 白名单内：写 `is_oa` 会让**每个批次**直接 HTTP 400
# （2026-10-05 实测踩坑：全部 28 批静默失败、命中 0）。顶层字段叫 `open_access`，
# 其内部的 `is_oa` 才是布尔值。改字段前先用单个 DOI 试一次。
SELECT = ",".join([
    "doi", "cited_by_count", "fwci", "citation_normalized_percentile",
    "cited_by_percentile_year", "counts_by_year", "is_retracted", "type",
    "open_access", "publication_year", "primary_topic", "best_oa_location",
])
BATCH = 50          # OpenAlex filter 的 OR 上限内
UA = "lit-review/1.0 (mailto:lit-review@example.org)"


def fetch_batch(dois, retries=3):
    """按 DOI 批量取 OpenAlex 记录。返回 {小写doi: record}。"""
    flt = "doi:" + "|".join(dois)
    url = f"{API}?filter={urllib.parse.quote(flt)}&per-page=100&select={SELECT}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=45) as r:
                data = json.loads(r.read().decode("utf-8"))
            out = {}
            for w in data.get("results", []):
                d = (w.get("doi") or "").replace("https://doi.org/", "").lower()
                if d:
                    out[d] = w
            return out
        except urllib.error.HTTPError as e:
            # 把响应体打出来 —— 否则「一个字段名写错」只会表现为「命中 0」，无从排查
            body = ""
            try:
                body = e.read(300).decode("utf-8", "replace")
            except Exception:
                pass
            if attempt == retries - 1:
                print(f"  [批次失败] HTTP {e.code}: {body[:240]}", file=sys.stderr)
                return {}
            time.sleep(2 * (attempt + 1))
        except Exception as e:
            if attempt == retries - 1:
                print(f"  [批次失败] {type(e).__name__}: {str(e)[:90]}", file=sys.stderr)
                return {}
            time.sleep(2 * (attempt + 1))
    return {}


def main():
    ap = argparse.ArgumentParser(description="用 OpenAlex 成熟计量字段富化检索结果")
    ap.add_argument("jsonfile")
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, help="只富化被引最高的前 N 篇（省配额）")
    ap.add_argument("--drop-retracted", action="store_true", help="直接剔除撤稿文献")
    args = ap.parse_args()

    if not os.path.exists(args.jsonfile):
        ap.error(f"找不到输入文件：{args.jsonfile}")

    with open(args.jsonfile, encoding="utf-8") as fh:
        recs = json.load(fh)
    if isinstance(recs, dict):
        for k in ("records", "results", "items"):
            if isinstance(recs.get(k), list):
                recs = recs[k]; break

    total = len(recs)
    order = sorted(range(total), key=lambda i: -(recs[i].get("cited") or 0))
    targets = order[: args.limit] if args.limit else order

    print(f"读入 {total} 篇，将富化 {len(targets)} 篇（每批 {BATCH}）", file=sys.stderr)
    hit, miss = 0, 0
    for start in range(0, len(targets), BATCH):
        idx = targets[start:start + BATCH]
        pairs = []
        for i in idx:
            d = (recs[i].get("doi") or "").strip().lower()
            if d:
                pairs.append((i, d))
        if not pairs:
            continue
        got = fetch_batch([d for _, d in pairs])
        for i, d in pairs:
            w = got.get(d)
            if not w:
                miss += 1
                continue
            r = recs[i]
            r["fwci"] = w.get("fwci")
            cnp = w.get("citation_normalized_percentile") or {}
            r["percentile"] = cnp.get("value")
            r["is_top_1_percent"] = cnp.get("is_in_top_1_percent")
            r["is_top_10_percent"] = cnp.get("is_in_top_10_percent")
            r["percentile_year"] = w.get("cited_by_percentile_year")
            r["counts_by_year"] = w.get("counts_by_year")
            r["is_retracted"] = w.get("is_retracted")
            r["oa_type"] = w.get("type")           # article / review / paratext …
            r["is_oa_api"] = (w.get("open_access") or {}).get("is_oa")
            pt = w.get("primary_topic") or {}
            r["topic"] = pt.get("display_name")
            r["subfield"] = ((pt.get("subfield") or {}).get("display_name"))
            if w.get("cited_by_count") and not r.get("cited"):
                r["cited"] = w["cited_by_count"]
            bo = w.get("best_oa_location") or {}
            if bo.get("pdf_url"):
                r["oa"] = bo["pdf_url"]
            hit += 1
        print(f"  {min(start + BATCH, len(targets))}/{len(targets)} … 命中 {hit} 缺失 {miss}",
              file=sys.stderr)
        time.sleep(0.3)   # 礼貌限速

    if args.drop_retracted:
        before = len(recs)
        recs = [r for r in recs if not r.get("is_retracted")]
        print(f"剔除撤稿 {before - len(recs)} 篇", file=sys.stderr)

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(recs, fh, ensure_ascii=False, indent=1)

    retracted = sum(1 for r in recs if r.get("is_retracted"))
    top1 = sum(1 for r in recs if r.get("is_top_1_percent"))
    top10 = sum(1 for r in recs if r.get("is_top_10_percent"))
    withfwci = sum(1 for r in recs if r.get("fwci") is not None)
    print(f"\n富化完成：命中 {hit} / 缺失 {miss}", file=sys.stderr)
    print(f"  有 fwci {withfwci} 篇；Top1% {top1} 篇；Top10% {top10} 篇；撤稿 {retracted} 篇",
          file=sys.stderr)
    print(f"  已写入 {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
