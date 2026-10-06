#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""lit_search.py —— 文献检索 / 去重 / DOI 校验 / 引用格式化

纯标准库实现（不需要 requests、不需要浏览器、不需要 API key），走三个免费开放源：
    openalex · crossref · semantic-scholar

设计取舍：这些源覆盖**英文/开放**文献；中文文献（知网）与付费全文走
`paper-search` 技能的浏览器链路，本脚本不碰。

用法示例
--------
  # 检索并按 markdown 输出（默认每源 100 条、按被引降序、带摘要与被引数）
  python lit_search.py "metal-organic framework water adsorption"

  # 只要高被引经典（找奠基文献用这个）
  python lit_search.py "MOF CO2 catalytic conversion" -n 200 --min-citations 100 --published-only

  # 指定源与格式（s2 无 API key 时常年 429，默认已不含该源）
  python lit_search.py "MOF CO2 dehydration" -n 200 --sources openalex,crossref -f bibtex

  # 多组关键词批量检索（覆盖不同子方向，推荐）
  python lit_batch.py queries.txt -n 200 --min-citations 10 -f ris --out all.ris

  # 校验 DOI 是否可解析（HEAD -> doi.org）
  python lit_search.py --doi 10.1016/j.jtte.2026.04.001 --validate

  # 批量：文件里每行一个 DOI / arXiv ID
  python lit_search.py file://refs.txt -f ris

  # 保存到文件
  python lit_search.py "MOF membrane" -n 30 -f json --out refs.json

格式: markdown | apa | ieee | bibtex | ris | json
"""
import argparse
import concurrent.futures
import json
import os
import re
import sys

# 控制台统一 UTF-8（2026-10-06 缺陷 #6）：本机默认代码页 cp936，会把中文打成乱码，
# 并把 cp936 无法表示的字符（如 CO₂ 的下标 ₂）退化成字面量 \\uXXXX。PRISMA 数字链走的就是 stderr。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "lit-review-skill/1.0 (academic use)"}
TIMEOUT = 30


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def http_json(url, timeout=TIMEOUT, headers=None):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def s2_key():
    """Semantic Scholar API key：环境变量优先，其次约定文件。

    查找顺序（取到即用）：
        1. 环境变量 SEMANTIC_SCHOLAR_API_KEY / S2_API_KEY
        2. 环境变量 S2_KEY_FILE 指向的文件
        3. <home>/.dsh/.keys/s2-api-key.txt      （DSH 默认密钥目录）
    文件按 UTF-8 读取（容忍 BOM），内容为纯 key。
    未配置时返回 None —— 此时 s2 源会恒返 429，故默认源里不含它。
    """
    for name in ("SEMANTIC_SCHOLAR_API_KEY", "S2_API_KEY"):
        v = os.environ.get(name)
        if v and v.strip():
            return v.strip()
    cands = [os.environ.get("S2_KEY_FILE"),
             os.path.join(os.path.expanduser("~"), ".dsh", ".keys", "s2-api-key.txt")]
    for p in cands:
        if not p:
            continue
        try:
            with open(p, encoding="utf-8-sig") as fh:
                v = fh.read().strip()
            if v:
                return v
        except OSError:
            pass
    return None


def default_sources():
    """默认检索源：配了 Semantic Scholar key 就三源全开，否则只开稳定可用的两源。"""
    base = "openalex,crossref"
    return (base + ",s2") if s2_key() else base


def doi_resolves(doi):
    """HEAD 到 doi.org 校验 DOI 是否真实可解析"""
    if not doi:
        return None
    url = "https://doi.org/" + urllib.parse.quote(doi.strip())
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, headers=UA, method=method)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return 200 <= r.status < 400
        except urllib.error.HTTPError as e:
            if e.code in (403, 405, 406):  # 有些出版商拒绝 HEAD，退回 GET 再试
                continue
            return False  # 404 等：DOI 确实不存在
        except Exception:
            return None  # 网络故障/超时：无法判定，不等于 DOI 无效
    return None


# --------------------------------------------------------------------------
# 数据源（统一输出结构: title, authors, year, venue, doi, cited, url, oa, type）
# --------------------------------------------------------------------------
def _clean(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _inverted_to_text(inv):
    """OpenAlex 的摘要以「倒排索引」返回（词 -> 位置表），还原成正文。

    实测约半数 OpenAlex 记录带该字段；不取它就只能靠标题筛选。
    """
    if not isinstance(inv, dict) or not inv:
        return None
    pos = {}
    for word, places in inv.items():
        for p in (places or []):
            if isinstance(p, int):
                pos[p] = word
    if not pos:
        return None
    return _clean(" ".join(pos[k] for k in sorted(pos))) or None


def _strip_markup(s):
    """Crossref 的 abstract 是 JATS XML 片段，去标签并解转义后压平。"""
    if not s:
        return None
    s = re.sub(r"<[^>]+>", " ", str(s))
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                 ("&quot;", '"'), ("&apos;", "'"), ("&nbsp;", " ")):
        s = s.replace(a, b)
    s = _clean(s)
    s = re.sub(r"^\s*abstract\s*[:.]?\s*", "", s, flags=re.I)
    return s or None


def src_openalex(query, n):
    url = ("https://api.openalex.org/works?search=%s&per-page=%d"
           % (urllib.parse.quote(query), n))
    out = []
    for w in http_json(url).get("results", []):
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        out.append({
            "title": _clean(w.get("title")),
            "authors": [_clean((a.get("author") or {}).get("display_name"))
                        for a in (w.get("authorships") or [])[:12]],
            "year": w.get("publication_year"),
            "venue": _clean(src.get("display_name")),
            "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower() or None,
            "cited": w.get("cited_by_count"),
            "oa": (w.get("open_access") or {}).get("oa_url"),
            "type": w.get("type"),
            "issn": _clean(src.get("issn_l")) or None,
            "abstract": _inverted_to_text(w.get("abstract_inverted_index")),
            "source": "openalex",
        })
    return out


def src_crossref(query, n):
    url = ("https://api.crossref.org/works?query=%s&rows=%d"
           % (urllib.parse.quote(query), n))
    out = []
    for w in http_json(url)["message"].get("items", []):
        dp = (w.get("issued") or {}).get("date-parts") or [[None]]
        out.append({
            "title": _clean((w.get("title") or [""])[0]),
            "authors": [_clean(" ".join(x for x in (a.get("given"), a.get("family")) if x))
                        for a in (w.get("author") or [])[:12]],
            "year": dp[0][0] if dp and dp[0] else None,
            "venue": _clean((w.get("container-title") or [""])[0]),
            "doi": _clean(w.get("DOI")).lower() or None,
            "cited": w.get("is-referenced-by-count"),
            "oa": None,
            "type": w.get("type"),
            "issn": _clean((w.get("ISSN") or [None])[0]) or None,
            "abstract": _strip_markup(w.get("abstract")),
            "source": "crossref",
        })
    return out


def src_s2(query, n):
    fields = ("title,year,venue,citationCount,externalIds,openAccessPdf,"
              "authors,publicationTypes,abstract")
    url = ("https://api.semanticscholar.org/graph/v1/paper/search?query=%s&limit=%d&fields=%s"
           % (urllib.parse.quote(query), min(n, 100), fields))
    out = []
    hdrs = dict(UA)
    key = s2_key()
    if key:
        hdrs["x-api-key"] = key
    for w in http_json(url, headers=hdrs).get("data", []):
        ext = w.get("externalIds") or {}
        out.append({
            "title": _clean(w.get("title")),
            "authors": [_clean(a.get("name")) for a in (w.get("authors") or [])[:12]],
            "year": w.get("year"),
            "venue": _clean(w.get("venue")),
            "doi": _clean(ext.get("DOI")).lower() or None,
            "cited": w.get("citationCount"),
            "oa": (w.get("openAccessPdf") or {}).get("url"),
            "type": ",".join(w.get("publicationTypes") or []) or None,
            "issn": None,
            "abstract": _clean(w.get("abstract")) or None,
            "source": "semantic-scholar",
        })
    return out


SOURCES = {"openalex": src_openalex, "crossref": src_crossref, "s2": src_s2}


# --------------------------------------------------------------------------
# 去重 / 过滤
# --------------------------------------------------------------------------
def _norm_doi(d):
    """规整 DOI，使正文与其补充材料/评审件归并到同一条。

    Crossref 会把 ACS 的 Supporting Information 作为独立记录返回，
    DOI 形如 10.1021/acs.iecr.5b03843.s001 —— 不剥掉后缀就会与正文各占一条。
    """
    if not d:
        return None
    d = str(d).strip().lower()
    d = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", d)
    d = re.sub(r"\.s\d{1,3}$", "", d)         # ACS SI: ...5b03843.s001
    d = re.sub(r"/v\d+/review\d*$", "", d)     # RSC 同行评审: .../v1/review3
    return d or None


def dedupe(records):
    """按 DOI 归一化去重；无 DOI 时退回 标题+年份。保留信息更全的那条。"""
    def richer(a, b):
        return a if (len(a.get("authors") or []) + (1 if a.get("cited") else 0)) >= \
                    (len(b.get("authors") or []) + (1 if b.get("cited") else 0)) else b

    by_key = {}
    for r in records:
        k = _norm_doi(r.get("doi")) or (re.sub(r"[^a-z0-9]", "", (r.get("title") or "").lower())[:60]
                                        + "|" + str(r.get("year") or ""))
        if not k.strip("|"):
            continue
        if k in by_key:
            merged = richer(by_key[k], r)
            merged = {**by_key[k], **r, **{x: y for x, y in merged.items() if y}}
            by_key[k] = merged
        else:
            by_key[k] = r
    return list(by_key.values())


def is_preprint(r):
    t = (r.get("type") or "").lower()
    v = (r.get("venue") or "").lower()
    return ("posted-content" in t) or ("preprint" in t) or ("arxiv" in v) or ("biorxiv" in v)


# 非文献实体：Crossref 会把补充材料分件、基金记录、同行评审意见等混进检索结果。
# 实测 --published-only 对它们完全无效（is_preprint 只认预印本），必须单独剔除。
NON_ARTICLE_TYPES = {
    "component", "grant", "peer-review", "paratext", "dataset", "standard",
    "journal-issue", "journal-volume", "proceedings", "database", "other",
    "reference-entry", "erratum", "editorial",
}


def is_non_article(r):
    """判断记录是否为非文献实体（补充材料/基金/评审意见/空题录）。"""
    if (r.get("type") or "").strip().lower() in NON_ARTICLE_TYPES:
        return True
    title = (r.get("title") or "").strip()
    if not title:                                     # grant 记录标题为空
        return True
    if re.match(r"^review for\b", title, re.I):       # RSC/ACS 同行评审意见
        return True
    return False


def apply_filters(recs, args):
    out = []
    for r in recs:
        if is_non_article(r):
            continue
        if args.min_year and (r.get("year") or 0) < args.min_year:
            continue
        if args.min_citations and (r.get("cited") or 0) < args.min_citations:
            continue
        if args.published_only and is_preprint(r):
            continue
        if args.preprint_only and not is_preprint(r):
            continue
        if args.oa_only and not r.get("oa"):
            continue
        out.append(r)
    if not args.keep_order:
        out.sort(key=lambda r: (-(r.get("cited") or 0), -(r.get("year") or 0)))
    return out


# --------------------------------------------------------------------------
# 格式化
# --------------------------------------------------------------------------
def _authors(r, style, limit=6):
    a = [x for x in (r.get("authors") or []) if x]
    if not a:
        return "Anon."
    if style == "apa":
        def apa1(n):
            parts = n.split()
            if len(parts) == 1:
                return parts[0]
            return "%s, %s" % (parts[-1], " ".join(p[0] + "." for p in parts[:-1]))
        s = ", ".join(apa1(x) for x in a[:limit])
        return s + (", et al." if len(a) > limit else "")
    if style == "ieee":
        def ieee1(n):
            parts = n.split()
            if len(parts) == 1:
                return parts[0]
            return "%s %s." % (" ".join(p[0] + "." for p in parts[:-1]), parts[-1])
        s = ", ".join(ieee1(x) for x in a[:limit])
        return s + (", et al." if len(a) > limit else "")
    return ", ".join(a[:limit]) + (" et al." if len(a) > limit else "")


def fmt_apa(r):
    y = r.get("year") or "n.d."
    doi = r.get("doi")
    tail = " https://doi.org/%s" % doi if doi else ((" " + r["oa"]) if r.get("oa") else "")
    return "%s (%s). %s. %s.%s" % (_authors(r, "apa"), y, r.get("title") or "",
                                   r.get("venue") or "", tail)


def fmt_ieee(r):
    doi = r.get("doi")
    tail = " doi: %s" % doi if doi else ((" [Online]. Available: " + r["oa"]) if r.get("oa") else "")
    return '%s, "%s," %s, %s.%s' % (_authors(r, "ieee"), r.get("title") or "",
                                    r.get("venue") or "Preprint", r.get("year") or "n.d.", tail)


def fmt_bibtex(r):
    key = (r.get("doi") or "").replace("/", "_").replace(".", "") or \
          (re.sub(r"[^A-Za-z0-9]", "", (r.get("title") or "ref"))[:16] + str(r.get("year") or ""))
    first = (r.get("authors") or ["anon"])[0].split()[-1].lower() if r.get("authors") else "anon"
    kind = "inproceedings" if (r.get("type") or "").lower().find("proceed") >= 0 else "article"
    lines = ["@%s{%s%s," % (kind, first, r.get("year") or ""),
             "  title   = {%s}," % (r.get("title") or ""),
             "  author  = {%s}," % " and ".join(r.get("authors") or []),
             "  year    = {%s}," % (r.get("year") or "")]
    if r.get("venue"):
        lines.append("  journal = {%s}," % r["venue"])
    if r.get("doi"):
        lines.append("  doi     = {%s}," % r["doi"])
    if r.get("oa"):
        lines.append("  url     = {%s}," % r["oa"])
    lines.append("}")
    return "\n".join(lines)


def fmt_ris(r):
    L = ["TY  - %s" % ("JOUR" if not is_preprint(r) else "UNPB")]
    for a in (r.get("authors") or []):
        L.append("AU  - %s" % a)
    L.append("TI  - %s" % (r.get("title") or ""))
    if r.get("venue"):
        L.append("JO  - %s" % r["venue"])
    if r.get("issn"):
        L.append("SN  - %s" % r["issn"])
    L.append("PY  - %s" % (r.get("year") or ""))
    if r.get("doi"):
        L.append("DO  - %s" % r["doi"])
    if r.get("oa"):
        L.append("UR  - %s" % r["oa"])
    # 被引数故意不写进 RIS —— Zotero 的 RIS translator 会把 N1 映射成该条目的子笔记，
    # 于是每篇文献都多出一条 "Cited by: N" 的垃圾笔记（2026-10-05 实测：导入 3 条 → 3 条笔记；
    # 若全量导入 1369 条就是 1369 条垃圾笔记）。被引数保留在 markdown / JSON 输出里用于分层，
    # 对 RIS 的用途（导入 Zotero 取题录）没有损失。要恢复旧行为就取消下面两行注释。
    # if r.get("cited") is not None:
    #     L.append("N1  - Cited by: %s" % r["cited"])
    if r.get("abstract"):
        L.append("AB  - %s" % r["abstract"])
    L.append("ER  - ")
    return "\n".join(L)


def fmt_markdown(recs, abstract_chars=200):
    lines = ["# 文献检索结果", "", "共 %d 条（已去重）" % len(recs), ""]
    for i, r in enumerate(recs, 1):
        tag = "[arXiv]" if is_preprint(r) else "[Published]"
        link = ("https://doi.org/%s" % r["doi"]) if r.get("doi") else (r.get("oa") or "")
        cite = ("  \n  _被引 %s_" % r["cited"]) if r.get("cited") is not None else ""
        lines.append("%d. **%s** %s%s" % (i, r.get("title") or "(no title)", tag, cite))
        lines.append("   %s (%s). %s" % (_authors(r, "plain", 4),
                                         r.get("year") or "n.d.", r.get("venue") or ""))
        if link:
            lines.append("   <%s>" % link)
        ab = r.get("abstract")
        if abstract_chars and ab:
            ab = ab if len(ab) <= abstract_chars else ab[:abstract_chars].rstrip() + " …"
            lines.append("   > %s" % ab)
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def fetch_all(query, sources, n, jobs=6):
    # 入口校验：未知源名必须报错退出。原先 `if s in SOURCES` 会静默丢弃未知源，
    # 全部源名都写错时返回 0 条却仍 exit 0（实测 2026-10-06，缺陷 #1）。
    unknown = [s for s in sources if s not in SOURCES]
    if unknown or not sources:
        print("[lit_search] 检索源无效: %s；可用源: %s"
              % (",".join(unknown) if unknown else "(空)", ",".join(SOURCES)), file=sys.stderr)
        sys.exit(2)
    recs = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = {ex.submit(SOURCES[s], query, n): s for s in sources if s in SOURCES}
        for f in concurrent.futures.as_completed(futs):
            name = futs[f]
            try:
                got = f.result()
                recs.extend(got)
                print("  [%s] %d 条" % (name, len(got)), file=sys.stderr)
            except Exception as e:  # noqa: BLE001
                print("  [%s] 失败: %s" % (name, str(e)[:90]), file=sys.stderr)
    return recs


def parse_doi_list(text):
    """每行一个 DOI 或 arXiv ID；arXiv ID 会转成 `10.48550/arXiv.<id>`。
    未识别的行不再静默丢弃，而是计数后警告（2026-10-06 缺陷 #8）。"""
    out = []
    skipped = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        s = re.sub(r"^doi:\s*", "", s, flags=re.I)
        m = re.search(r"(10\.\d{4,9}/[^\s]+)", s)
        if m:
            out.append(m.group(1).rstrip(".,;"))
            continue
        # arXiv：arXiv:2502.18427 / arXiv:2502.18427v2 / 裸 2502.18427(v2)
        a = re.search(r"(?:arxiv[:\s]+)?(\d{4}\.\d{4,5})(?:v\d+)?", s, flags=re.I)
        if a:
            out.append("10.48550/arXiv." + a.group(1))
            continue
        skipped.append(s[:60])
    if skipped:
        print("  [warn] %d 行未能识别为 DOI / arXiv ID，已跳过：%s"
              % (len(skipped), " | ".join(skipped[:3])), file=sys.stderr)
    return out


def _resolve_arxiv(doi):
    """用 arXiv API 解析 `10.48550/arXiv.<id>`；不是该前缀则返回 None。

    存在的理由：arXiv 的 DataCite DOI **并非都被 OpenAlex 收录**（实测 `1706.03762` OpenAlex 404
    而 arXiv API 200），只靠 DOI 通道会漏。arXiv API 原生不提供被引数（cited 恒 None）。
    """
    m = re.match(r"10\.48550/arxiv\.(.+)$", doi, flags=re.I)
    if not m:
        return None
    aid = m.group(1)
    try:
        req = urllib.request.Request(
            "http://export.arxiv.org/api/query?id_list=" + urllib.parse.quote(aid), headers=UA)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read()
        import xml.etree.ElementTree as ET
        ns = {"a": "http://www.w3.org/2005/Atom"}
        e = ET.fromstring(raw).find("a:entry", ns)
        if e is None:
            return None
        title = _clean(e.findtext("a:title", "", ns))
        if not title:
            return None
        pub = e.findtext("a:published", "", ns) or ""
        return {
            "title": title,
            "authors": [_clean(a.findtext("a:name", "", ns)) for a in e.findall("a:author", ns)],
            "year": int(pub[:4]) if pub[:4].isdigit() else None,
            "venue": "arXiv",
            "doi": doi.lower(),
            "cited": None,
            "oa": "https://arxiv.org/pdf/" + aid,
            "type": "preprint",
            "source": "arxiv",
        }
    except Exception:  # noqa: BLE001
        return None


def resolve_dois(dois):
    """把 DOI 列表变成记录：先查 Crossref，失败时**回退 OpenAlex**。

    arXiv 的 `10.48550/*` 只有 OpenAlex 收录（Crossref 一律 404），
    没有这层回退的话「file:// 支持 arXiv ID」就只是空承诺（2026-10-06 缺陷 #8）。
    """
    out = []
    for d in dois:
        first_err = None
        try:
            w = http_json("https://api.crossref.org/works/" + urllib.parse.quote(d))["message"]
            dp = (w.get("issued") or {}).get("date-parts") or [[None]]
            out.append({
                "title": _clean((w.get("title") or [""])[0]),
                "authors": [_clean(" ".join(x for x in (a.get("given"), a.get("family")) if x))
                            for a in (w.get("author") or [])],
                "year": dp[0][0] if dp and dp[0] else None,
                "venue": _clean((w.get("container-title") or [""])[0]),
                "doi": _clean(w.get("DOI")).lower(),
                "cited": w.get("is-referenced-by-count"),
                "oa": None, "type": w.get("type"), "source": "crossref",
            })
            continue
        except Exception as e:  # noqa: BLE001
            first_err = e
        try:
            w = http_json("https://api.openalex.org/works/doi:" + urllib.parse.quote(d))
            _loc = (w.get("primary_location") or {}).get("source") or {}
            out.append({
                "title": _clean(w.get("title")),
                "authors": [_clean((a.get("author") or {}).get("display_name"))
                            for a in (w.get("authorships") or [])],
                "year": w.get("publication_year"),
                "venue": _clean(_loc.get("display_name")),
                "doi": (_clean(w.get("doi")).split("doi.org/")[-1].lower() or d.lower()),
                "cited": w.get("cited_by_count"),
                "oa": (w.get("open_access") or {}).get("oa_url"),
                "type": w.get("type"), "source": "openalex",
            })
        except Exception as e2:  # noqa: BLE001
            # 第三层回退：arXiv 自己的 API（OpenAlex 未收录该预印本时仍能拿到）
            arx = _resolve_arxiv(d)
            if arx is not None:
                out.append(arx)
            else:
                print("  [warn] %s -> crossref:%s / openalex:%s"
                      % (d, str(first_err)[:40], str(e2)[:40]), file=sys.stderr)
    return out


def main():
    ap = argparse.ArgumentParser(description="文献检索 / 去重 / 校验 / 引用格式化")
    ap.add_argument("query", nargs="?", help="检索词；或 file://path 走批量 DOI 模式")
    ap.add_argument("--doi", help="单个 DOI（等价于 file:// 单行）")
    ap.add_argument("-n", type=int, default=100,
                    help="每个源取多少条（默认 100；单源上限 OpenAlex 200 / Crossref 1000）")
    ap.add_argument("--sources", default=default_sources(),
                    help="逗号分隔: openalex,crossref,s2（默认 openalex,crossref；"
                         "检测到 Semantic Scholar API key 时自动加上 s2）")
    ap.add_argument("-f", "--format", default="markdown",
                    choices=["markdown", "apa", "ieee", "bibtex", "ris", "json"])
    ap.add_argument("--min-year", type=int)
    ap.add_argument("--min-citations", type=int)
    ap.add_argument("--published-only", action="store_true", help="排除预印本")
    ap.add_argument("--preprint-only", action="store_true", help="只要预印本")
    ap.add_argument("--oa-only", action="store_true", help="只要开放获取")
    ap.add_argument("--validate", action="store_true", help="校验 DOI 可解析性")
    ap.add_argument("--keep-order", action="store_true", help="保持源返回顺序（默认按被引/年份排序）")
    ap.add_argument("--abstract-chars", type=int, default=200,
                    help="markdown 里摘要显示多少字（0=不显示；RIS/BibTeX 始终完整）")
    ap.add_argument("--out", help="写入文件（默认 stdout）")
    args = ap.parse_args()

    # ---- 收集记录 ----
    if args.doi or (args.query and args.query.startswith("file://")):
        if args.doi:
            dois = [args.doi]
        else:
            path = args.query[len("file://"):]
            with open(path, encoding="utf-8", errors="replace") as fh:
                dois = parse_doi_list(fh.read())
        print("解析 %d 个 DOI ..." % len(dois), file=sys.stderr)
        recs = resolve_dois(dois)
    else:
        if not args.query:
            ap.error("需要检索词，或用 --doi / file://")
        srcs = [s.strip() for s in args.sources.split(",") if s.strip()]
        print("检索: %s  (源: %s)" % (args.query, ",".join(srcs)), file=sys.stderr)
        recs = fetch_all(args.query, srcs, args.n)

    recs = dedupe(recs)
    recs = apply_filters(recs, args)

    if args.validate:
        print("校验 DOI ...", file=sys.stderr)
        for r in recs:
            if r.get("doi"):
                r["doi_ok"] = doi_resolves(r["doi"])

    # ---- 输出 ----
    if args.format == "json":
        text = json.dumps(recs, ensure_ascii=False, indent=2)
    elif args.format == "markdown":
        text = fmt_markdown(recs, args.abstract_chars)
    elif args.format == "bibtex":
        text = "\n\n".join(fmt_bibtex(r) for r in recs)
    elif args.format == "ris":
        text = "\n\n".join(fmt_ris(r) for r in recs)
    elif args.format == "apa":
        text = "\n\n".join(fmt_apa(r) for r in recs)
    else:
        text = "\n\n".join(fmt_ieee(r) for r in recs)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("已写入 %s（%d 条）" % (args.out, len(recs)), file=sys.stderr)
    else:
        print(text)
        print("\n[共 %d 条]" % len(recs), file=sys.stderr)


if __name__ == "__main__":
    main()
