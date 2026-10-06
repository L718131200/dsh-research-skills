#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""merge_libs.py —— 把多份检索结果合并成一个总库（并集去重）。

为什么需要它
------------
同一课题常被分成好几轮检索，各自落在不同文件甚至不同盘（例如按 MOF 口径的一批、
按 CO₂ 广口径的一批），彼此**交集可能很小**（实测两批 1369 + 2763 篇，DOI 交集仅 159），
也就是**互补而非重复**。要"整体掌握"，就得把它们并成一个库再统一富化与挑重点 ——
否则你会一直在某一批上做判断，以为那就是全部。

用法
----
  python merge_libs.py 总库.json a.json b.json c.json
  python merge_libs.py 总库.json *.json --drop-non-article --report 合并报告.md

  # 各自加来源标记（便于事后按来源分组，不影响 lit-review 其它脚本）
  python merge_libs.py 总库.json a.json b.json --tag-source

说明
----
- 去重规则复用 `lit_search.dedupe`：DOI 归一化（无 DOI 退回 标题+年份），
  重复时保留信息更全的一条并把非空字段合并。
- `--drop-non-article` 剔除补充材料/基金记录/同行评审意见等非文献实体
  （`lit_search.is_non_article`），Crossref 结果里这类噪音不少。
- 合并后建议紧接着跑 `enrich_papers.py`，再跑 `rank_papers.py`。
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


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lit_search as L  # noqa: E402


def load_any(path):
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        for k in ("records", "results", "items", "merged", "works"):
            if isinstance(d.get(k), list):
                return d[k]
        for v in d.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return v
    return []


def main():
    ap = argparse.ArgumentParser(description="合并多份检索结果为一个总库（并集去重）")
    ap.add_argument("out", help="输出的合并 JSON")
    ap.add_argument("inputs", nargs="+", help="一份或多份检索 JSON")
    ap.add_argument("--drop-non-article", action="store_true",
                    help="剔除补充材料/基金记录/评审意见等非文献实体")
    ap.add_argument("--tag-source", action="store_true",
                    help="给每条加 source_lib 字段，记录它来自哪份文件")
    ap.add_argument("--report", help="额外输出一份 markdown 合并报告")
    args = ap.parse_args()

    all_recs, per = [], []
    for p in args.inputs:
        if not os.path.exists(p):
            print(f"[跳过] 不存在: {p}", file=sys.stderr)
            continue
        recs = load_any(p)
        if args.tag_source:
            for r in recs:
                r["source_lib"] = os.path.basename(p)
        per.append((os.path.basename(p), len(recs)))
        all_recs.extend(recs)

    total_in = len(all_recs)
    non_article = 0
    if args.drop_non_article:
        kept = [r for r in all_recs if not L.is_non_article(r)]
        non_article = total_in - len(kept)
        all_recs = kept

    merged = L.dedupe(all_recs)
    merged.sort(key=lambda r: -(r.get("cited") or 0))

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, ensure_ascii=False, indent=1)

    withabs = sum(1 for r in merged if r.get("abstract"))
    print("合并统计：", file=sys.stderr)
    for name, n in per:
        print(f"   {name:<40} {n:>6}", file=sys.stderr)
    print(f"   ── 合计原始 {total_in} 条", file=sys.stderr)
    if args.drop_non_article:
        print(f"   ── 剔除非文献实体 -{non_article}", file=sys.stderr)
    print(f"   ── **并集去重后 {len(merged)} 篇**（含摘要 {withabs}）", file=sys.stderr)
    print(f"   已写入 {args.out}", file=sys.stderr)

    if args.report:
        lines = ["# 检索库合并报告", "",
                 f"- 合并后总库：`{args.out}`", f"- **并集去重后 {len(merged)} 篇**（含摘要 {withabs} 篇）", "",
                 "## 来源", "", "| 文件 | 条数 |", "|---|---:|"]
        for name, n in per:
            lines.append(f"| `{name}` | {n} |")
        lines += [f"| **合计** | **{total_in}** |", ""]
        if args.drop_non_article:
            lines += [f"剔除非文献实体：{non_article} 条", ""]
        lines += ["## 合并后被引 Top 20", "", "| 被引 | 年 | 标题 | DOI |", "|---:|---|---|---|"]
        for r in merged[:20]:
            lines.append("| {} | {} | {} | `{}` |".format(
                r.get("cited") or 0, r.get("year") or "?",
                (r.get("title") or "").replace("|", "/")[:90], r.get("doi") or ""))
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"   报告: {args.report}", file=sys.stderr)


if __name__ == "__main__":
    main()
