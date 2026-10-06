#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""refs_from_json.py —— 把 lit_batch.py / lit_search.py 的 JSON 结果转成其它格式。

为什么需要它
------------
`lit_batch.py` 一次只能输出一种格式（`-f ris` 或 `-f markdown` 二选一）。要同时拿到
「导入 Zotero 的 RIS」和「带摘要/被引数的精读清单」，跑两次就意味着**重复检索两遍网络**
（实测 6 组关键词约 2 分钟）。本脚本复用同一个 JSON 一次转出多种格式，并把检索结果留档成
可反复取用的中间产物 —— 检索一次，剩余派生全部离线完成。

用法
----
  # 检索一次，存 JSON（信息最全，含摘要）
  python lit_batch.py 检索词表.txt -n 200 -f json --out 首轮.json

  # 从该 JSON 派生（不再联网）
  python refs_from_json.py 首轮.json -f ris                       --out 首轮.ris
  python refs_from_json.py 首轮.json -f markdown --abstract-chars 300 --out 首轮.md
  python refs_from_json.py 首轮.json -f markdown --min-citations 50 --top 50 --out 精读清单.md
  python refs_from_json.py 首轮.json -f bibtex                    --out 首轮.bib

  # 不给 --out 就打印到 stdout（慎用：全量可能上万行）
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


def sort_key(rec, by):
    if by == "citations":
        return -(rec.get("cited") or 0)
    if by == "year":
        return -(int(rec.get("year") or 0))
    return 0


def main():
    ap = argparse.ArgumentParser(description="把检索 JSON 转成 RIS/BibTeX/Markdown/APA/IEEE")
    ap.add_argument("jsonfile", help="lit_batch.py -f json 或 lit_search.py -f json 的输出")
    ap.add_argument("-f", "--format", default="ris",
                    choices=["ris", "bibtex", "markdown", "apa", "ieee", "json"])
    ap.add_argument("--abstract-chars", type=int, default=200,
                    help="markdown 摘要显示字数（0=不显示；RIS/BibTeX 始终完整）")
    ap.add_argument("--min-citations", type=int, help="只保留被引 >= N 的条目")
    ap.add_argument("--min-year", type=int, help="只保留年份 >= N 的条目")
    ap.add_argument("--max-year", type=int, help="只保留年份 <= N 的条目")
    ap.add_argument("--sort", default="citations", choices=["citations", "year", "none"],
                    help="排序依据（默认按被引降序）")
    ap.add_argument("--skip", type=int, default=0,
                    help="跳过排序后的前 N 条（用于「先小批量验证过、再全量」的场景，避免重复导入）")
    ap.add_argument("--top", type=int, help="只取前 N 条（分层清单用）")
    ap.add_argument("--out", help="写入文件（默认 stdout）")
    args = ap.parse_args()

    if not os.path.exists(args.jsonfile):
        ap.error(f"找不到输入文件：{args.jsonfile}")

    with open(args.jsonfile, encoding="utf-8") as fh:
        recs = json.load(fh)
    if isinstance(recs, dict):  # 兼容 {"records": [...]} 之类的外壳
        for k in ("records", "results", "items", "merged"):
            if isinstance(recs.get(k), list):
                recs = recs[k]
                break

    total = len(recs)
    if args.min_citations is not None:
        recs = [r for r in recs if (r.get("cited") or 0) >= args.min_citations]
    if args.min_year is not None:
        recs = [r for r in recs if (r.get("year") or 0) >= args.min_year]
    if args.max_year is not None:
        recs = [r for r in recs if (r.get("year") or 0) and int(r["year"]) <= args.max_year]
    if args.sort != "none":
        recs = sorted(recs, key=lambda r: sort_key(r, args.sort))
    if args.skip:
        recs = recs[args.skip:]
    if args.top:
        recs = recs[: args.top]

    if args.format == "json":
        text = json.dumps(recs, ensure_ascii=False, indent=2)
    elif args.format == "markdown":
        text = L.fmt_markdown(recs, args.abstract_chars)
    elif args.format == "bibtex":
        text = "\n\n".join(L.fmt_bibtex(r) for r in recs)
    elif args.format == "ris":
        text = "\n\n".join(L.fmt_ris(r) for r in recs)
    elif args.format == "apa":
        text = "\n\n".join(L.fmt_apa(r) for r in recs)
    else:
        text = "\n\n".join(L.fmt_ieee(r) for r in recs)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"{total} 篇读入 → 筛选后 {len(recs)} 篇 → 已写入 {args.out}",
              file=sys.stderr)
    else:
        print(text)
        print(f"\n[共 {len(recs)} 篇（读入 {total}）]", file=sys.stderr)


if __name__ == "__main__":
    main()
