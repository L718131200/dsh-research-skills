#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""lit_batch.py —— 多组关键词批量检索、合并去重，输出一份总表。

为什么需要它
------------
单个查询在 OpenAlex 每源最多给 200 条，而「摸清一个方向」要覆盖不同子方向
（如 催化 / 光催化 / 电催化 / 环加成 各一组关键词）。实测 5 组关键词约 100 秒
可合并出 400 篇唯一文献，且跨查询重叠很少（30 篇）——说明子方向确实互补。

用法
----
  # queries.txt 每行一个检索词（# 开头为注释）
  python lit_batch.py queries.txt -n 200 --min-citations 10 -f markdown --out all.md
  python lit_batch.py queries.txt -n 200 --min-citations 10 -f ris --out all.ris

  # 也可以直接给多个检索词
  python lit_batch.py --queries "MOF photocatalytic CO2 reduction" "MOF CO2 cycloaddition"

  # 找奠基文献：高被引阈值 + 排除预印本
  python lit_batch.py queries.txt -n 200 --min-citations 100 --published-only

输出
----
  - 合并去重后的总表（格式由 -f 决定；RIS/BibTeX 可直接导入 Zotero）
  - stderr 打印每组关键词的命中数与被引最高的几篇，便于判断哪个查询最有效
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


def read_queries(path):
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(s)
    return out


def main():
    ap = argparse.ArgumentParser(description="多组关键词批量检索并合并去重")
    ap.add_argument("listfile", nargs="?", help="每行一个检索词的文件（# 开头为注释）")
    ap.add_argument("--queries", nargs="*", help="直接给出检索词（可多个）")
    ap.add_argument("-n", type=int, default=200,
                    help="每个源每组取多少条（默认 200，即 OpenAlex 单源上限）")
    ap.add_argument("--sources", default=None,
                    help="逗号分隔: openalex,crossref,s2；默认按可用凭据自动决定"
                         "（有 S2 key 则自动加 s2，与 lit_search.py 一致）")
    ap.add_argument("-f", "--format", default="markdown",
                    choices=["markdown", "apa", "ieee", "bibtex", "ris", "json"])
    ap.add_argument("--min-year", type=int)
    ap.add_argument("--min-citations", type=int)
    ap.add_argument("--published-only", action="store_true", help="排除预印本")
    ap.add_argument("--preprint-only", action="store_true", help="只要预印本")
    ap.add_argument("--oa-only", action="store_true", help="只要开放获取")
    ap.add_argument("--keep-order", action="store_true", help="保持源返回顺序")
    ap.add_argument("--abstract-chars", type=int, default=200,
                    help="markdown 里摘要显示多少字（0=不显示；RIS/BibTeX 始终完整）")
    ap.add_argument("--out", help="写入文件（默认 stdout）")
    args = ap.parse_args()

    queries = []
    if args.listfile:
        queries = read_queries(args.listfile)
    if args.queries:
        queries.extend(args.queries)
    if not queries:
        ap.error("需要 listfile 或 --queries 提供至少一个检索词")

    # 2026-10-06：默认源与 lit_search.py 统一 —— 否则"有 key 就自动加 s2"只在单查询路径成立，
    # 而数据重建走的正是批量路径（实测日志「源: openalex,crossref」），会静默少一个源。
    # ⚠️ default_sources() 返回的**已经是**逗号分隔字符串（如 "openalex,crossref,s2"）。
    # 这里先前误写成 ",".join(L.default_sources())，会把字符串逐字符拆成 o,p,e,n,a,l,e,x,…
    # → fetch_all 的入口校验判定为未知源 → exit 2 且不产文件（2026-10-06 由黑盒测试发现）。
    _src = args.sources or L.default_sources()
    srcs = [s.strip() for s in _src.split(",") if s.strip()]
    print("批量检索 %d 组关键词（源: %s，每组每源 %d 条）"
          % (len(queries), ",".join(srcs), args.n), file=sys.stderr)

    allrecs = []
    per_query = []
    for i, q in enumerate(queries, 1):
        print("\n[%d/%d] %s" % (i, len(queries), q), file=sys.stderr)
        try:
            got = L.fetch_all(q, srcs, args.n)
        except Exception as e:  # noqa: BLE001
            print("  [跳过] %s" % str(e)[:90], file=sys.stderr)
            got = []
        for r in got:
            r["query_used"] = q
        per_query.append((q, len(got)))
        allrecs.extend(got)

    merged = L.dedupe(allrecs)
    merged = L.apply_filters(merged, args)

    print("\n=== 汇总 ===", file=sys.stderr)
    for q, c in per_query:
        print("  %-54s 原始 %d 条" % (q[:54], c), file=sys.stderr)
    print("  合并去重后 %d 篇（原始合计 %d 条）" % (len(merged), len(allrecs)), file=sys.stderr)
    print("  含摘要 %d 篇；含被引数 %d 篇"
          % (sum(1 for r in merged if r.get("abstract")),
             sum(1 for r in merged if r.get("cited") is not None)), file=sys.stderr)
    print("  被引最高的 5 篇:", file=sys.stderr)
    for r in sorted(merged, key=lambda x: -(x.get("cited") or 0))[:5]:
        print("    %6s  %s" % (r.get("cited"), (r.get("title") or "")[:76]), file=sys.stderr)

    if args.format == "json":
        text = json.dumps(merged, ensure_ascii=False, indent=2)
    elif args.format == "markdown":
        text = L.fmt_markdown(merged, args.abstract_chars)
    elif args.format == "bibtex":
        text = "\n\n".join(L.fmt_bibtex(r) for r in merged)
    elif args.format == "ris":
        text = "\n\n".join(L.fmt_ris(r) for r in merged)
    elif args.format == "apa":
        text = "\n\n".join(L.fmt_apa(r) for r in merged)
    else:
        text = "\n\n".join(L.fmt_ieee(r) for r in merged)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("\n已写入 %s（%d 篇）" % (args.out, len(merged)), file=sys.stderr)
    else:
        print(text)
        print("\n[共 %d 篇]" % len(merged), file=sys.stderr)


if __name__ == "__main__":
    main()
