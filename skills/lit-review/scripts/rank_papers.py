#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""rank_papers.py —— 从海量检索结果里自动挑出「重要的几篇」，为构建知识网络服务。

为什么需要它
------------
`lit_batch.py` 一次能捞回上千篇（实测 6 组关键词 → 1369 篇），但**没有人要读几千篇**。
真正的需求是「找很多 → 挑几个好的」。被引数单独用不够：老综述永远赢、新星被埋、
非本主题的高被引混进来。本脚本把「什么算重要」做成**可复现、可调参的评分**，
并保证**子方向覆盖**（光催化/电催化/加氢/环加成/综述各出几篇）——这套骨架就是知识网络的节点。

评分公式（可在 --weights 里调）
------------------------------
    score = 0.35*经典性 + 0.25*被引速度 + 0.25*期刊权重 + 0.15*新近性
    - 经典性：log10(被引+1)/log10(3000)，封顶 1.0
    - 被引速度：被引 / 文献年龄  → 专治「老文章赢在时间」，能挖出新星
    - 期刊权重：Nature/Science/JACS/CSR/Angew… 白名单加权
    - 新近性：越新越高

用法
----
  # 最常用：从检索 JSON 挑 14 篇，按子方向分组，输出 markdown + 每篇一张卡片
  python rank_papers.py 首轮.json --top 14 --out-md 重要文献.md --cards-dir 文献卡片

  # 只要某方向、只要近几年
  python rank_papers.py 首轮.json --tag 光催化 --min-year 2023 --top 10 --out-md 光催化.md

  # 调整权重（例如更看重新星）
  python rank_papers.py 首轮.json --weights 0.2,0.5,0.2,0.1 --top 12 --out-md x.md

输出
----
  - markdown 报告：按子方向分组，含分数、理由、DOI 与摘要（供后续 LLM 提炼要点）
  - --cards-dir：每篇一个 Obsidian 卡片（YAML frontmatter + 双链），直接进你的知识网络
  - --out-csv / stdout 表格，便于再加工
"""
import argparse
import csv
import datetime
import json
import math
import os
import re
import shutil
import sys

# 控制台统一 UTF-8（2026-10-06 缺陷 #6）：本机默认代码页 cp936，会把中文打成乱码，
# 并把 cp936 无法表示的字符（如 CO₂ 的下标 ₂）退化成字面量 \\uXXXX。PRISMA 数字链走的就是 stderr。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import time

# ---------------------------------------------------------------- 检索画像（profile）
#
# 设计原则（2026-10-06 重构）：**流程代码不因换课题而改。**
# 易变的领域知识（主题口径、分桶规则、期刊权重）全部放在 `profiles/*.toml`；
# 换课题 = 复制一份 profile 改内容，不动本文件任何一行。
#
# 历史教训：重构前这些规则（约 130 行）硬编码在这里，于是每次课题角度变化
# （MOF → CO₂ 催化、检索范围加入干重整…）都必须改代码，同一脚本被不同会话反复改；
# 而 skill 目录当时没有版本控制，改动既无 diff 也无法回滚。
PROFILE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "profiles")

# 以下由 load_profile() 在 main() 里填充 —— 这里**不再硬编码任何领域规则**
PATTERNS = {}      # {名字: 正则字符串}
SCOPES = {}        # {名字: "title_abstract" | "title_abstract_venue"}
TAG_RULES = []     # [(分桶名, 已编译正则)]，顺序 = 标签匹配顺序
VENUE_WEIGHTS = [] # [(已编译正则, 倍数)]
TAG_PRIORITY = []  # 主方向优先级（末尾自动补「其他」）
TOPIC_RULES = {}   # {口径名: {"require": [...], "exclude": [...]}}
TOPIC_LABEL = {}   # {口径名: 人类可读名}
NAMESPACE = ""     # [meta] namespace —— 机器用标识
DIRECTION_TAG = "" # 卡片 frontmatter 的方向标签（默认 方向/{namespace}）
DIRECTION_LINK = ""# 卡片正文双链目标（默认 = [meta] label）

CURRENT_YEAR = datetime.date.today().year   # 可被 --year 覆盖（原写死 2026 → 排序随年份漂移）


def find_profile(explicit=None):
    """决定用哪份 profile：显式参数优先，否则取 profiles/ 下唯一的 .toml。"""
    if explicit:
        if not os.path.exists(explicit):
            raise FileNotFoundError(f"指定的 profile 不存在：{explicit}")
        return explicit
    if not os.path.isdir(PROFILE_DIR):
        raise FileNotFoundError(
            f"找不到 profile 目录：{PROFILE_DIR}\n"
            "  lit-review 的领域规则（主题口径/分桶/期刊权重）已外置到 profiles/*.toml，必须有一份才能跑。\n"
            "  可复制 profiles/co2-catalysis.toml 改成自己课题，再用 --profile 指定。")
    cands = sorted(f for f in os.listdir(PROFILE_DIR) if f.endswith(".toml"))
    if not cands:
        raise FileNotFoundError(f"{PROFILE_DIR} 下没有 .toml 文件")
    if len(cands) > 1:
        # 2026-10-06：多份时优先 default.toml —— 否则"复制一份 profile 换课题"
        # 会让所有省略 --profile 的示例命令集体失效（这正是原先扩展性主张不成立的原因之一）
        if "default.toml" in cands:
            return os.path.join(PROFILE_DIR, "default.toml")
        raise ValueError(
            f"profiles/ 下有 {len(cands)} 份 profile，请用 --profile 指定其中之一：{cands}\n"
            "  或把想默认使用的那份另存为 profiles/default.toml")
    return os.path.join(PROFILE_DIR, cands[0])


def load_profile(path):
    """读 TOML 画像并填充全局规则对象。返回原始 dict。"""
    global PATTERNS, SCOPES, TAG_RULES, VENUE_WEIGHTS, TAG_PRIORITY
    global TOPIC_RULES, TOPIC_LABEL, NAMESPACE, DIRECTION_TAG, DIRECTION_LINK
    try:
        import tomllib
        with open(path, "rb") as fh:
            prof = tomllib.load(fh)
    except ImportError:                              # Python <= 3.10 兜底
        import tomli as tomllib                      # type: ignore
        with open(path, "rb") as fh:
            prof = tomllib.load(fh)

    raw = dict(prof.get("patterns") or {})
    dash = raw.pop("dash", "")
    PATTERNS = {k: v.replace("{dash}", dash) for k, v in raw.items()}
    SCOPES = dict(prof.get("scopes") or {})


    buckets = prof.get("buckets", [])
    TAG_RULES = [(b["name"], re.compile(b["pattern"].replace("{dash}", dash), re.I)) for b in buckets]
    TAG_PRIORITY = [n for _, n in sorted((b.get("priority", 99), b["name"]) for b in buckets)] + ["其他"]
    # ⚠️ 必须带 re.I：原实现是 re.compile(..., re.I)；漏掉会让 ^nature$ 匹配不上 "Nature"
    VENUE_WEIGHTS = [(re.compile(v["pattern"], re.I), float(v["weight"])) for v in prof.get("venue", [])]

    topics = prof.get("topic") or {}
    TOPIC_RULES = {k: {"require": cfg.get("require", []), "exclude": cfg.get("exclude", [])}
                   for k, cfg in topics.items()}
    TOPIC_LABEL = {k: cfg.get("label", k) for k, cfg in topics.items()}

    # 预警（2026-10-06 缺陷 #3）：[topic] 的 require/exclude 引用的名字必须在 [patterns] 里存在，
    # 否则该口径恒 0 条却仍 exit 0。这里只**警告**（画像里可能含别人用不到的口径）；
    # 真正被 --topic 选中的那个口径在 main 里硬校验、报错退出。
    _miss = sorted({n for c in TOPIC_RULES.values()
                    for n in (c["require"] + c["exclude"]) if n not in PATTERNS})
    if _miss:
        print("rank_papers: 警告 — profile %s 有 [topic] 引用了不存在的 pattern 名: %s（该口径会恒 0 条）"
              % (os.path.basename(path), ", ".join(_miss)), file=sys.stderr)

    # 课题身份（2026-10-06）：卡片方向标签与双链目标也由画像决定
    meta = prof.get("meta") or {}
    NAMESPACE = meta.get("namespace") or meta.get("name") or ""
    _dt = meta.get("direction_tag")
    DIRECTION_TAG = (_dt.replace("{namespace}", NAMESPACE) if _dt
                     else (f"方向/{NAMESPACE}" if NAMESPACE else ""))
    _dl = meta.get("direction_link")
    DIRECTION_LINK = (_dl.replace("{namespace}", NAMESPACE) if _dl
                      else (meta.get("label") or NAMESPACE))
    return prof


def primary_tag(rec):
    for t in TAG_PRIORITY:
        if t in rec["_tags"]:
            return t
    return "其他"


def venue_weight(venue):
    v = (venue or "").strip()
    for pat, w in VENUE_WEIGHTS:
        if pat.search(v):
            return w
    return 1.0


def tags_of(rec):
    blob = ((rec.get("title") or "") + ". " + (rec.get("abstract") or "")[:1200])
    out = [name for name, pat in TAG_RULES if pat.search(blob)]
    # 若经过 enrich_papers.py 富化，OpenAlex 的 type 是权威值（article/review/paratext），
    # 比用正则猜"综述"可靠：命中则强制加入，未命中则移除正则的误判。
    oa_type = (rec.get("oa_type") or "").lower()
    if oa_type == "review":
        if "综述" not in out:
            out.insert(0, "综述")
    elif oa_type:
        out = [t for t in out if t != "综述"]
    return out or ["其他"]


def rank_key(rec, mode):
    """排序键（降序用负数）。默认 cited —— 有文献计量学依据；score 是本脚本的启发式。"""
    if mode == "cited":
        return -(rec.get("cited") or 0)
    if mode == "fwci":
        return -(rec.get("fwci") or 0)
    if mode == "velocity":
        y = int(rec.get("year") or 0)
        return -((rec.get("cited") or 0) / max(1, CURRENT_YEAR - y)) if y else 0
    return -rec["_score"]


def citekey(rec):
    au = (rec.get("authors") or [])
    first = ""
    if au:
        first = re.sub(r"[^A-Za-z]", "", au[0].split()[-1] if au[0].split() else "")
    year = str(rec.get("year") or "n")
    word = ""
    if rec.get("title"):
        for w in re.findall(r"[A-Za-z]{4,}", rec["title"]):
            if w.lower() not in ("with", "from", "into", "over", "using", "based", "their",
                                 "this", "that", "highly", "efficient", "study", "studies"):
                word = w.lower(); break
    return f"{first.lower()}{year}{word}"[:40] or f"ref{abs(hash(rec.get('title',''))) % 99999}"


def score_of(rec, weights):
    w_classic, w_velocity, w_venue, w_recent = weights
    cited = rec.get("cited") or 0
    year = int(rec.get("year") or 0)

    classic = min(1.0, math.log10(cited + 1) / math.log10(3001)) if cited > 0 else 0.0
    age = max(1, CURRENT_YEAR - year) if year else 12
    velocity = min(1.0, (cited / age) / 80.0) if cited > 0 else 0.0
    venue = min(1.0, venue_weight(rec.get("venue")) / 3.0)
    recent = min(1.0, max(0.0, (year - 2008) / (CURRENT_YEAR - 2008))) if year else 0.0

    total = (w_classic * classic + w_velocity * velocity +
             w_venue * venue + w_recent * recent)
    return total, {"经典性": classic, "被引速度": velocity,
                   "期刊权重": venue, "新近性": recent}


def reason_of(rec, parts):
    bits = []
    cited, year = rec.get("cited") or 0, rec.get("year") or "?"
    if parts["经典性"] >= 0.75:
        bits.append(f"经典（被引 {cited}）")
    if parts["被引速度"] >= 0.5 and (CURRENT_YEAR - int(year or CURRENT_YEAR)) <= 6:
        bits.append(f"新星（{year} 年起均被引 {(cited / max(1, CURRENT_YEAR - int(year))):.0f}/年）")
    if parts["期刊权重"] >= 0.73:
        bits.append(f"顶刊 {rec.get('venue')}")
    if not bits:
        bits.append("综合分靠前")
    return "；".join(bits)


# ---------------------------------------------------------------- 主流程

def load(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        for k in ("records", "results", "items", "merged"):
            if isinstance(data.get(k), list):
                return data[k]
    return data


def main():
    ap = argparse.ArgumentParser(description="从检索结果里自动挑出重要文献（评分+分方向）")
    ap.add_argument("jsonfile")
    ap.add_argument("--top", type=int, default=14, help="总共选多少篇（默认 14）")
    ap.add_argument("--per-tag", type=int, default=3, help="每个子方向至少几篇（默认 3）")
    ap.add_argument("--tag", action="append", help="只保留这些方向（可重复）；默认全部")
    ap.add_argument("--min-year", type=int)
    ap.add_argument("--min-citations", type=int)
    ap.add_argument("--require-abstract", action="store_true", help="只保留有摘要的（便于提炼）")
    ap.add_argument("--weights", default="0.35,0.25,0.25,0.15",
                    help="经典性,被引速度,期刊权重,新近性")
    ap.add_argument("--max-per-author", type=int, default=2, help="同一第一作者最多几篇")
    ap.add_argument("--sort", default="cited", choices=["cited", "score", "fwci", "velocity"],
                    help="排序依据。cited=原始被引（默认；Thelwall 2025 证实它至少不劣于各类领域归一化指标）；"
                         "fwci=领域加权引文影响力；velocity=年均被引；score=启发式综合分（本脚本自造，仅作参考）")
    ap.add_argument("--keep-retracted", action="store_true",
                    help="保留撤稿文献。默认剔除 —— 引用已撤稿的工作是硬伤，不是排序偏好问题")
    ap.add_argument("--topic", default=None,
                    help="主题口径；可选值由 profile 的 [topic] 决定（co2-catalysis 画像提供 "
                         "mof / co2 / co2-nomof / any）。不指定则取 profile 里定义的第一个")
    ap.add_argument("--profile", default=None,
                    help="检索画像 TOML 路径（领域规则：主题口径/分桶/期刊权重）；"
                         "不指定则自动使用 profiles/ 下唯一的 .toml")
    ap.add_argument("--year", type=int, default=None,
                    help="时间基准年（默认取系统年）；影响\u201c新近性/被引速度\u201d与报告里的年均被引")
    ap.add_argument("--out-md", help="markdown 报告输出路径")
    ap.add_argument("--cards-dir", help="每篇一张 Obsidian 卡片的输出目录")
    ap.add_argument("--clean-cards", action="store_true",
                    help="把 --cards-dir 里不属于本次结果、也不属于本次报告/csv 的 .md "
                         "移入 _stale-<时间戳>/（不删除；默认只警告）")
    ap.add_argument("--out-csv", help="csv 输出路径")
    args = ap.parse_args()

    # 加载检索画像：领域规则（主题口径 / 分桶 / 期刊权重）全部来自 profile，本脚本不含领域知识
    try:
        _prof_path = find_profile(args.profile)
        prof = load_profile(_prof_path)
    except (FileNotFoundError, ValueError) as e:
        ap.error(str(e))
    if args.topic is None:
        args.topic = next(iter(TOPIC_RULES))
    if args.topic not in TOPIC_RULES:
        ap.error(f"--topic {args.topic!r} 不在这份 profile 里；可选：{list(TOPIC_RULES)}")
    global CURRENT_YEAR
    CURRENT_YEAR = args.year or datetime.date.today().year
    print(f"画像：{prof.get('meta', {}).get('name', '?')}（{os.path.basename(_prof_path)}）"
          f"｜口径 --topic {args.topic} = {TOPIC_LABEL[args.topic]}｜基准年 {CURRENT_YEAR}", file=sys.stderr)

    weights = tuple(float(x) for x in args.weights.split(","))
    if len(weights) != 4:
        ap.error("--weights 需要 4 个数字")

    recs = load(args.jsonfile)
    total_in = len(recs)

    # 数据完整性（2026-10-06 缺陷 #2 的 rank 侧）：enrich_papers.py 对**每条**记录都写 is_retracted。
    # 若某条带了其它 enrich 字段却没有它，多半是该字段被改名/写坏 —— 撤稿过滤对它**静默失效**。
    _sus_ret = sum(1 for r in recs if isinstance(r, dict)
                   and ("fwci" in r or "cited_by_percentile_year" in r) and "is_retracted" not in r)
    if _sus_ret:
        print(f"  [warn] {_sus_ret}/{total_in} 篇富化记录缺少 is_retracted 字段 —— 可能字段名被写坏，"
              f"撤稿过滤对它们失效；建议重跑 enrich_papers.py", file=sys.stderr)

    # 硬校验实际使用的口径（2026-10-06 缺陷 #3）：pattern 名写错会让 ②/⑤ 恒 0 且 exit 0、零警告。
    _rule = TOPIC_RULES.get(args.topic)
    if _rule is not None:
        _miss = sorted({n for n in (_rule["require"] + _rule["exclude"]) if n not in PATTERNS})
        if _miss:
            print("rank_papers: --topic %s 引用了 [patterns] 中不存在的名字: %s；已定义: %s"
                  % (args.topic, ", ".join(_miss), ", ".join(sorted(PATTERNS))), file=sys.stderr)
            sys.exit(2)

    # 1) 主题相关性过滤（口径由 --topic 决定，见 TOPIC_LABEL）
    def _topic_hit(r):
        """口径完全由 profile 的 [topic] 描述：require 全命中 且 exclude 全不命中。
        require/exclude 里写的是 [patterns] 里的名字；每个名字扫哪些字段由 [scopes] 决定
        （默认 title+abstract，可设 title_abstract_venue）。"""
        rule = TOPIC_RULES[args.topic]

        def text_of(name):
            s = (r.get("title") or "") + " " + (r.get("abstract") or "")
            if SCOPES.get(name) == "title_abstract_venue":
                s += " " + (r.get("venue") or "")
            return s

        def hits(name):
            pat = PATTERNS.get(name)
            return bool(pat and re.search(pat, text_of(name), re.I))

        return all(hits(n) for n in rule["require"]) and not any(hits(n) for n in rule["exclude"])

    rel = [r for r in recs if _topic_hit(r)]
    n_topic = len(rel)          # PRISMA 第②步的锚点：此后的过滤只改 rel，不再改这个数

    # 2) 撤稿过滤（默认开启）—— 必须排在其它过滤器**之前**，否则 PRISMA 数字会失真：
    #    撤稿篇往往没有摘要，若先做 --require-abstract 就会被提前删掉、撤稿计数变 0。
    n_retracted = 0
    if not args.keep_retracted:
        kept = []
        for r in rel:
            if r.get("is_retracted"):
                n_retracted += 1
            else:
                kept.append(r)
        rel = kept

    # 3) 可选过滤
    if args.min_year:
        rel = [r for r in rel if (r.get("year") or 0) and int(r["year"]) >= args.min_year]
    if args.min_citations is not None:
        rel = [r for r in rel if (r.get("cited") or 0) >= args.min_citations]
    if args.require_abstract:
        rel = [r for r in rel if r.get("abstract")]

    # 4) 打分
    for r in rel:
        s, parts = score_of(r, weights)
        r["_score"] = s
        r["_parts"] = parts
        r["_tags"] = tags_of(r)
        r["_key"] = citekey(r)
        r["_reason"] = reason_of(r, parts)

    # 4) 分桶 + 每桶限流，保证覆盖与多样
    all_tags = sorted({t for r in rel for t in r["_tags"]})
    want_tags = args.tag or all_tags
    buckets = {t: sorted([r for r in rel if t in r["_tags"]], key=lambda x: rank_key(x, args.sort))
               for t in want_tags}

    picked, seen_author = [], {}
    # 先每桶取 per-tag 篇
    for t in want_tags:
        n = 0
        for r in buckets.get(t, []):
            if r["_key"] in {p["_key"] for p in picked}:
                continue
            first = (r.get("authors") or ["?"])[0]
            if seen_author.get(first, 0) >= args.max_per_author:
                continue
            picked.append(r); seen_author[first] = seen_author.get(first, 0) + 1
            n += 1
            if n >= args.per_tag:
                break
    # 再用高分补足 --top —— ⚠️ 若指定了 --tag，补足池**也必须**限定在这些方向内，
    # 否则会把完全不属于该方向的高分文章塞进结果（2026-10-05 自检抓到）。
    pool = rel
    if args.tag:
        want = set(args.tag)
        pool = [r for r in rel if want & set(r["_tags"])]
    for r in sorted(pool, key=lambda x: rank_key(x, args.sort)):
        if len(picked) >= args.top:
            break
        if r["_key"] in {p["_key"] for p in picked}:
            continue
        first = (r.get("authors") or ["?"])[0]
        if seen_author.get(first, 0) >= args.max_per_author:
            continue
        picked.append(r); seen_author[first] = seen_author.get(first, 0) + 1
    picked = picked[: args.top]

    # PRISMA 式数字链：写综述要能给出这条链，而不是只说"我查了很多"（PRISMA 2020）
    n_retract_all = sum(1 for r in recs if r.get("is_retracted"))
    tail = f"  [全库标注撤稿 {n_retract_all} 篇]" if n_retract_all else ""
    basis = {"cited": "（原始被引 —— Thelwall 2025 证实其至少不劣于各类领域归一化指标）",
             "fwci": "（OpenAlex 领域加权影响力）",
             "velocity": "（年均被引）",
             "score": "（⚠️ 本脚本自造的启发式，无文献计量学依据）"}[args.sort]
    print("PRISMA 流程计数：", file=sys.stderr)
    print(f"  ① 检索结果（读入）          {total_in}{tail}", file=sys.stderr)
    print(f"  ② 主题过滤后（{TOPIC_LABEL[args.topic]}） {n_topic}", file=sys.stderr)
    # 缺陷 #9（2026-10-06）：不传 --topic 时默认取画像**第一个**口径，与本库不匹配时会静默滤掉
    # 绝大部分记录（实测 ①125 → ②2），退出码仍是 0，极易被当成"这库就这么多相关文献"。
    if total_in >= 20 and n_topic < total_in * 0.2:
        print(f"  [warn] 口径「{TOPIC_LABEL[args.topic]}」只保留 {n_topic}/{total_in}"
              f"（{100.0 * n_topic / total_in:.1f}%）—— 该口径可能不适用于本库；"
              f"确认无误前建议改用 --topic any", file=sys.stderr)
    print(f"  ③ 其中剔除撤稿              {n_retracted}"
          f"{'（--keep-retracted，未剔除）' if args.keep_retracted else ''}", file=sys.stderr)
    print(f"  ④ 叠加其它过滤后            {len(rel)}", file=sys.stderr)
    print(f"  ⑤ 最终精选                  {len(picked)}", file=sys.stderr)
    print(f"  排序依据：--sort {args.sort} {basis}", file=sys.stderr)
    for t in want_tags:
        print(f"     {t}: {len(buckets.get(t, []))} 篇可选", file=sys.stderr)

    # 5) markdown 报告
    if args.out_md:
        sort_note = {
            "cited": "原始被引（有依据：Thelwall & Jiang 2025 用 97,816 篇 REF 文章证实，原始被引至少不劣于各类领域归一化指标）",
            "fwci": "OpenAlex 领域加权引文影响力 `fwci`",
            "velocity": "年均被引（被引 / 年龄）",
            "score": "启发式综合分（本脚本自造，仅作参考）",
        }[args.sort]
        lines = ["# 重要文献精选", "",
                 f"> 输入 **{total_in}** 篇 → 主题过滤（{TOPIC_LABEL[args.topic]}）**{n_topic}** 篇"
                 f" → 剔除撤稿 **{n_retracted}** 篇 → 叠加条件过滤后 **{len(rel)}** 篇"
                 f" → 精选 **{len(picked)}** 篇。",
                 f"> 排序依据：**{sort_note}**。",
                 "> 由 `rank_papers.py` 生成；换参数重跑即可换一批，上面这条数字链可复现（PRISMA 式）。"]
        if any(r.get("fwci") is not None for r in picked):
            lines.append("> `fwci`/`Top%` 来自 OpenAlex 的领域+年代归一化指标（由 `enrich_papers.py` 补入），"
                         "作为**并排的补充证据**，未混入排序权重。")
        if args.sort == "score":
            lines.append(f"> ⚠️ 当前用启发式综合分 `{weights[0]}×经典性 + {weights[1]}×被引速度 + "
                         f"{weights[2]}×期刊权重 + {weights[3]}×新近性` —— **这是本脚本自造的，没有文献"
                         f"计量学依据**，适合想兼顾新星的探索；正式综述建议用 `--sort cited`。")
        lines.append("")
        # 分组口径：默认按「主方向」（一篇只出现一次）；指定 --tag 时按 _tags 归属并去重。
        # ⚠️ 若不这样做，"综述"的优先级会吞掉方向 —— 2026-10-05 实测 `--tag 光催化` 时
        # 报告里几乎看不到光催化文章（全被归到"综述"组），而卡片却已生成，两边对不上。
        if args.tag:
            _seen, groups = set(), []
            # 去重顺序用 TAG_PRIORITY（更"专属"的方向优先），而不是 --tag 的书写顺序，
            # 否则 `--tag 加氢制燃料 --tag 光催化` 会把光催化文章误归到加氢组。
            _order = [x for x in TAG_PRIORITY if x in args.tag] + \
                     [x for x in args.tag if x not in TAG_PRIORITY]
            for t in _order:
                g = [r for r in picked if t in r["_tags"] and r["_key"] not in _seen]
                for r in g:
                    _seen.add(r["_key"])
                if g:
                    groups.append((t, g))
            _rest = [r for r in picked if r["_key"] not in _seen]
            if _rest:
                groups.append(("其他", _rest))
        else:
            groups = [(t, [r for r in picked if primary_tag(r) == t]) for t in TAG_PRIORITY]
            groups = [(t, g) for t, g in groups if g]

        # 知识网络骨架：按 _tags 多归属 —— 一篇文章可以出现在多个方向行，
        # 这正是"知识网络"要暴露的交叉点（下方分节表则按主方向唯一归属，避免重复计篇）。
        lines += ["## 知识网络骨架", "",
                  "把每个方向做成一个 MOC 节点，指向该方向的卡片；卡片之间靠 `[[方向]]` 双链自动成图。",
                  "> 本表按**多归属**统计（一篇可出现在多个方向），下方分节表每篇只归一个主方向。", "",
                  "| 方向 | 篇数 | 卡片 |", "|---|---:|---|"]
        for t in TAG_PRIORITY:
            g = [r for r in picked if t in r["_tags"]]
            if g:
                lines.append("| {} | {} | {} |".format(
                    t, len(g), " · ".join(f"[[{r['_key']}]]" for r in g)))
        lines.append("")

        for t, group in groups:
            lines += [f"## {t}", "",
                      "| 被引 | fwci | Top% | 年 | 标题 | 期刊 | 兼属 | DOI |",
                      "|---:|---:|:--:|---|---|---|---|---|"]
            for r in sorted(group, key=lambda x: rank_key(x, args.sort)):
                others = "、".join(x for x in r["_tags"] if x != t)
                fw = r.get("fwci")
                fw_s = f"{fw:.1f}" if isinstance(fw, (int, float)) else "—"
                pct = ("1%" if r.get("is_top_1_percent")
                       else "10%" if r.get("is_top_10_percent") else "—")
                lines.append("| {} | {} | {} | {} | {} | {} | {} | `{}` |".format(
                    r.get("cited") or 0, fw_s, pct, r.get("year") or "?",
                    (r.get("title") or "").replace("|", "/"),
                    (r.get("venue") or "").replace("|", "/"),
                    others or "—", r.get("doi") or ""))
            lines.append("")
        lines += ["## 逐篇明细（摘要供提炼要点）", ""]
        for i, r in enumerate(sorted(picked, key=lambda x: rank_key(x, args.sort)), 1):
            metrics = []
            if r.get("fwci") is not None:
                metrics.append(f"fwci **{r['fwci']:.1f}**")
            if r.get("is_top_1_percent"):
                metrics.append("**Top 1%**")
            elif r.get("is_top_10_percent"):
                metrics.append("Top 10%")
            if r.get("topic"):
                metrics.append(r["topic"])
            lines += [f"### {i}. [[{r['_key']}]] {r.get('title')}",
                      "",
                      f"- **{r.get('year')}** · {r.get('venue')} · 被引 **{r.get('cited')}**",
                      f"- 计量指标：{' · '.join(metrics) if metrics else '（未富化 —— 跑 `enrich_papers.py` 可补 fwci / Top% / 撤稿标记）'}",
                      f"- 入选理由：{r['_reason']}",
                      f"- 方向：{'、'.join(r['_tags'])}",
                      f"- DOI：`{r.get('doi')}`　作者：{', '.join((r.get('authors') or [])[:4])}",
                      ""]
            if r.get("abstract"):
                lines += ["> " + (r["abstract"][:900].replace("\n", " ")), ""]
            else:
                lines += ["> （该源未提供摘要，需取全文）", ""]
        os.makedirs(os.path.dirname(os.path.abspath(args.out_md)) or ".", exist_ok=True)
        with open(args.out_md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print(f"已写入 {args.out_md}", file=sys.stderr)

    # 6) Obsidian 卡片
    if args.cards_dir:
        os.makedirs(args.cards_dir, exist_ok=True)

        def _safe_name(rec):
            return re.sub(r'[\\/:*?"<>|]', "_", rec["_key"])[:60] + ".md"

        # 卡片目录是「本次结果」的镜像：换参数重跑会换一批文章，旧卡片若不清理，
        # 目录里的篇数就会和报告对不上（2026-10-05 实测：14 篇的报告配了 22 张卡片）。
        wanted = {_safe_name(r) for r in picked}
        # 保护本次要写出的报告/csv：清理发生在写报告之后，报告本身必然不在 wanted 里，
        # 不保护就会被当成"上次残留"删掉（2026-10-06 实测踩到，见 CHANGELOG）。
        protected = set()
        for p in (args.out_md, args.out_csv):
            if p:
                protected.add(os.path.basename(os.path.abspath(p)))
        existing = {f for f in os.listdir(args.cards_dir) if f.endswith(".md")}
        stale = existing - wanted - protected
        if stale:
            if args.clean_cards:
                # 不再直接删除：卡片上可能已有人工补充的页码/逐字引文/条件矩阵行，误删不可恢复。
                # 改为移入 _stale-<时间戳>/ 并写清单，由用户决定何时清空。
                stamp = time.strftime("%Y%m%d-%H%M%S")
                trash = os.path.join(args.cards_dir, "_stale-" + stamp)
                os.makedirs(trash, exist_ok=True)
                for f in sorted(stale):
                    shutil.move(os.path.join(args.cards_dir, f), os.path.join(trash, f))
                with open(os.path.join(trash, "MOVED.txt"), "w", encoding="utf-8") as fh:
                    fh.write("由 rank_papers.py --clean-cards 于 %s 移入（未删除）：\n" % stamp)
                    for f in sorted(stale):
                        fh.write("  - %s\n" % f)
                print(f"已把 {len(stale)} 个不属于本次结果的文件移入 {trash}（未删除）", file=sys.stderr)
            else:
                print(f"⚠️ 卡片目录里有 {len(stale)} 个不属于本次结果的文件（多半是上次运行残留）："
                      f"{'、'.join(sorted(stale)[:4])}{'…' if len(stale) > 4 else ''}\n"
                      f"   目录篇数会与报告不符；加 --clean-cards 可自动清理。", file=sys.stderr)

        for r in picked:
            fm = ["---",
                  f"citekey: {r['_key']}",
                  f"title: \"{(r.get('title') or '').replace(chr(34), chr(39))}\"",
                  f"year: {r.get('year') or ''}",
                  f"venue: \"{(r.get('venue') or '').replace(chr(34), chr(39))}\"",
                  f"doi: {r.get('doi') or ''}",
                  f"cited: {r.get('cited') or 0}",
                  f"score: {r['_score']:.2f}",
                  f"authors: [{', '.join(chr(34) + a.replace(chr(34), chr(39)) + chr(34) for a in (r.get('authors') or []))}]",
                  "tags:",
                  "  - 文献",
                  ] + [f"  - {t}" for t in r["_tags"]] + (
                      [f"  - {DIRECTION_TAG}"] if DIRECTION_TAG else []) + [
                  "---", "",
                  f"# {r.get('title')}", "",
                  f"- 入选理由：{r['_reason']}",
                  "- 关联：" + (f"[[{DIRECTION_LINK}]] · " if DIRECTION_LINK else "")
                  + " · ".join(f"[[{t}]]" for t in r["_tags"]),
                  f"- DOI：https://doi.org/{r.get('doi')}", "",
                  "## 摘要", "",
                  (r.get("abstract") or "（未提供摘要，需取全文）"), "",
                  "## 我的提炼（待填）", "",
                  "- 核心贡献：",
                  "- 关键数据/条件：",
                  "- 与本课题的关系：",
                  ""]
            safe = _safe_name(r)
            with open(os.path.join(args.cards_dir, safe), "w", encoding="utf-8") as fh:
                fh.write("\n".join(fm))
        print(f"已写入 {len(picked)} 张卡片到 {args.cards_dir}", file=sys.stderr)

    # 7) csv
    if args.out_csv:
        with open(args.out_csv, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["score", "cited", "year", "venue", "title", "doi", "tags", "reason"])
            for r in sorted(picked, key=lambda x: rank_key(x, args.sort)):
                w.writerow([f"{r['_score']:.3f}", r.get("cited") or 0, r.get("year") or "",
                            r.get("venue") or "", r.get("title") or "", r.get("doi") or "",
                            "|".join(r["_tags"]), r["_reason"]])
        print(f"已写入 {args.out_csv}", file=sys.stderr)

    if not (args.out_md or args.cards_dir or args.out_csv):
        for i, r in enumerate(sorted(picked, key=lambda x: rank_key(x, args.sort)), 1):
            year = int(r.get("year") or 0)
            if args.sort == "fwci":
                metric = (f"fwci {r['fwci']:>7.1f}" if r.get("fwci") is not None else "fwci     n/a")
            elif args.sort == "velocity":
                metric = f"年均 {(r.get('cited') or 0) / max(1, CURRENT_YEAR - year):>6.1f}" if year else "年均    n/a"
            elif args.sort == "score":
                metric = f"综合分 {r['_score']:.2f}"
            else:
                metric = f"被引 {r.get('cited') or 0:>5}"
            top = "★" if r.get("is_top_1_percent") else ("·" if r.get("is_top_10_percent") else " ")
            print(f"{i:>2}. {top} {metric}  {r.get('year')}  {' / '.join(r['_tags']):<14} "
                  f"{(r.get('title') or '')[:64]}")


if __name__ == "__main__":
    main()
