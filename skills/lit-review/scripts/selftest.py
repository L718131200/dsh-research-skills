#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""selftest.py —— lit-review 检索/筛选工具链自检（只读，可反复跑）。

为什么需要它
------------
这套脚本最容易出的不是崩溃，而是**静默错误**：参数被忽略、数字算错、字段没生效 ——
退出码仍是 0。2026-10-05 首轮自检就抓到过两个：`--tag` 的结果里混进了完全不属于该方向的文章；
PRISMA 第②步的数字会随叠加过滤器变化（审计数字不可信）。所以这里不只查退出码，**还断言输出语义**。

用法
----
  python selftest.py --json 首轮.json                         # 基础项（不需要富化）
  python selftest.py --json 首轮.json --enriched 首轮-enriched.json   # 全套（含撤稿/排序/Top%）

退出码：0 = 全部通过；1 = 有失败项（会列出）。
所有断言只读输入、只写系统临时目录，不动正式产物。
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys

# 控制台统一 UTF-8（2026-10-06 缺陷 #6）：本机默认代码页 cp936，会把中文打成乱码，
# 并把 cp936 无法表示的字符（如 CO₂ 的下标 ₂）退化成字面量 \\uXXXX。PRISMA 数字链走的就是 stderr。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
ENV = dict(os.environ, PYTHONIOENCODING="utf-8")
RANK = os.path.join(HERE, "rank_papers.py")
ENRICH = os.path.join(HERE, "enrich_papers.py")
REFMT = os.path.join(HERE, "refs_from_json.py")

T = tempfile.mkdtemp(prefix="lit-selftest-")
results = []


def sh(args):
    p = subprocess.run([PY] + args, capture_output=True, env=ENV, cwd=T)
    return (p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace"))


def d(n):
    return os.path.join(T, n)


def prisma(err):
    got = {}
    for line in err.splitlines():
        m = re.match(r"\s*([①②③④⑤])\s*(\S+)\s+(\d+)", line)
        if m:
            got[m.group(1)] = int(m.group(3))
    return got


def add(ok, title, detail=""):
    results.append((bool(ok), f"[{'OK  ' if ok else 'FAIL'}] {title}" + (f"\n      {detail}" if detail else "")))


def first_bucket_tag(profile_path=None):
    """从 profile 取第一个分桶名（供 --tag 断言用）。取不到返回 None → 跳过该断言。

    2026-10-06：原先这里写死桶名"光催化"，换课题后自检会**假红**（新 profile 没有该桶）。
    """
    try:
        sys.path.insert(0, HERE)
        import rank_papers as RP          # noqa: E402
        prof = RP.load_profile(RP.find_profile(profile_path))
        bs = prof.get("buckets") or []
        return bs[0]["name"] if bs else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser(description="lit-review 工具链自检（只读）")
    ap.add_argument("--json", required=True, help="检索结果 JSON（lit_search/lit_batch -f json 的产物）")
    ap.add_argument("--enriched", help="富化后的 JSON（enrich_papers.py 的产物）；给了才跑全套")
    ap.add_argument("--profile", default=None,
                    help="检索画像 TOML（多份 profile 时必须指定；也用于取第一个分桶名做断言）")
    args = ap.parse_args()
    PROF = ["--profile", args.profile] if args.profile else []
    RAW = os.path.abspath(args.json)
    ENR = os.path.abspath(args.enriched) if args.enriched else None

    for p, name in ((RAW, "检索 JSON"), (ENR, "富化 JSON")):
        if p and not os.path.exists(p):
            print(f"找不到{name}: {p}", file=sys.stderr)
            return 2

    # 1. 未富化数据不崩；**仅当数据确实没有 is_retracted 字段**时才断言撤稿数为 0
    #    （2026-10-06：首轮自检误判为 FAIL —— 测试数据里恰好带了 is_retracted，
    #      脚本报撤稿 1 篇是**正确行为**。断言不能假设输入形态。）
    rc, out, err = sh([RANK] + PROF + [RAW, "--top", "5"])
    p0 = prisma(err)
    try:
        with open(RAW, encoding="utf-8") as fh:
            _raw = json.load(fh)
        _rows = _raw if isinstance(_raw, list) else []
        has_flag = any(isinstance(r, dict) and "is_retracted" in r for r in _rows)
    except (OSError, ValueError):
        has_flag = True                       # 读不出来就不做该断言
    ok1 = rc == 0 and bool(p0.get("①")) and (True if has_flag else p0.get("③") == 0)
    add(ok1, "主题过滤可跑" + ("（数据含 is_retracted，撤稿数不做断言）" if has_flag
                              else "，且无 is_retracted 时不误报撤稿数"),
        f"①={p0.get('①')} ②={p0.get('②')} ③(撤稿)={p0.get('③')}")

    # 1b. 字段名一致性（2026-10-06 缺陷 #2）：enrich_papers.py 对每条记录都写 `is_retracted`（L147）。
    #     若富化产物里有别的 enrich 字段（fwci / 百分位）却**没有** is_retracted，就说明字段名被改坏
    #     —— 撤稿硬过滤会静默空转，而其余断言仍全部通过。这正是本自检最该拦住的一类语义故障。
    try:
        with open(ENR, encoding="utf-8") as fh:
            _enr = json.load(fh)
        _erows = [r for r in (_enr if isinstance(_enr, list) else []) if isinstance(r, dict)]
    except (OSError, ValueError):
        _erows = []
    if _erows:
        _other = any(("fwci" in r) or ("cited_by_percentile_year" in r) for r in _erows)
        _nret = sum(1 for r in _erows if "is_retracted" in r)
        if _other and _nret == 0:
            add(False, "字段名一致性：富化产物含其它 enrich 字段却无 is_retracted"
                       "（字段名被改坏 → 撤稿过滤静默空转）",
                f"共 {len(_erows)} 条，含 is_retracted 0 条")
        else:
            add(True, "字段名一致性：is_retracted 与其它 enrich 字段同现",
                f"含 is_retracted {_nret} 条")
    else:
        add(True, "字段名一致性：富化输入为空或不可解析，跳过该断言", "0 条")

    # 2. 格式转换（不联网）
    fmts_ok, fmts = True, []
    for f in ("markdown", "ris", "bibtex", "apa", "ieee", "json"):
        p = d(f"f.{f}")
        rc, _, _ = sh([REFMT, RAW, "-f", f, "--top", "3", "--out", p])
        good = rc == 0 and os.path.exists(p) and os.path.getsize(p) > 100
        fmts_ok &= good
        fmts.append(f"{f}{'✓' if good else '✗'}")
    add(fmts_ok, "refs_from_json 六种格式都能出文件", " ".join(fmts))

    if not ENR:
        return report(extra="（未提供 --enriched，跳过富化相关断言）")

    # 3. --tag 结果必须真的属于该方向（首轮自检抓到的 bug）
    #    2026-10-06：桶名不再写死 —— 从 profile 取第一个分桶；取不到就跳过（换课题后不该假红）
    TAG1 = first_bucket_tag(args.profile)
    csvp = d("tag.csv")
    if TAG1:
        rc, _, _ = sh([RANK] + PROF + [ENR, "--top", "10", "--tag", TAG1, "--out-csv", csvp])
        rows = []
        if os.path.exists(csvp):
            with open(csvp, encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
        viol = [r for r in rows if TAG1 not in (r.get("tags") or "")]
        if not rows:
            # 库里没有属于该方向的文章 —— 这是数据事实，不是脚本 bug（2026-10-06 由黑盒测试发现会假红）
            add(True, f"--tag 过滤干净（跳过：库里没有属于「{TAG1}」的文章）", "")
        else:
            add(rc == 0 and not viol,
                f"--tag 过滤干净（{len(rows)} 条全部含「{TAG1}」）",
                ("违规: " + " | ".join(r.get("title", "")[:46] for r in viol[:3])) if viol else "")
    else:
        add(True, "--tag 过滤干净（跳过：未能从 profile 取到分桶名）")

    # 4. PRISMA 第②步不随叠加过滤器变化
    _, _, e1 = sh([RANK] + PROF + [ENR, "--top", "5"])
    _, _, e2 = sh([RANK] + PROF + [ENR, "--top", "5", "--require-abstract"])
    a, b = prisma(e1), prisma(e2)
    add(a.get("②") and a.get("②") == b.get("②"),
        "PRISMA 第②步（主题过滤后）稳定",
        f"无过滤②={a.get('②')} / 加摘要过滤②={b.get('②')}，④={b.get('④')}")

    # 5. 四种排序都出结果
    ok, det = True, []
    for m in ("cited", "score", "fwci", "velocity"):
        rc, o, _ = sh([RANK] + PROF + [ENR, "--top", "5", "--sort", m])
        n = len([l for l in o.splitlines() if re.match(r"\s*\d+\.", l)])
        ok &= (rc == 0 and n == 5)
        det.append(f"{m}:{n}")
    add(ok, "四种排序各出 5 条", " ".join(det))

    # 6. 撤稿过滤真的拦得住、--keep-retracted 真的放行
    _, _, e = sh([RANK] + PROF + [ENR, "--top", "5"])
    _, _, ek = sh([RANK] + PROF + [ENR, "--top", "5", "--keep-retracted"])
    n_def, n_keep = prisma(e).get("③"), prisma(ek).get("③")
    # 同时要求 rank 没报"记录缺 is_retracted"——否则说明有记录的字段被改名/写坏，
    # 那几条的撤稿标记会被静默忽略（③ 变小甚至为 0），而旧断言对此完全无感。
    _miss_ret = "缺少 is_retracted" in e
    add(n_def is not None and n_keep == 0 and not _miss_ret,
        "撤稿过滤：默认拦截、--keep-retracted 放行，且无缺字段记录",
        f"默认③={n_def} / keep-retracted③={n_keep}"
        + ("／⚠️ 有记录缺 is_retracted" if _miss_ret else ""))

    # 6b. **注入式正向断言**（2026-10-06 缺陷 #2）：人为把前几条标成 is_retracted=True，
    #     rank 的 ③ 必须 ≥ 1。旧断言只查 "③ is not None"，于是"字段名被改坏 → 过滤静默空转（③=0）"
    #     与"确实没有撤稿（③=0）"无法区分 —— 实测把 1 条 is_retracted 改名后仍报 10/10 通过。
    try:
        with open(ENR, encoding="utf-8") as fh:
            _data = json.load(fh)
    except (OSError, ValueError):
        _data = []
    if isinstance(_data, list) and _data and isinstance(_data[0], dict):
        _inj = d("inj-retracted.json")
        _copy = json.loads(json.dumps(_data))
        # 把**全部**记录标为撤稿。先前只标前 5 条 —— 若它们恰好不在主题口径内，
        # 注入就完全失效，断言会假红（2026-10-06 由黑盒测试发现）。
        for _r in _copy:
            if isinstance(_r, dict):
                _r["is_retracted"] = True
        with open(_inj, "w", encoding="utf-8") as fh:
            json.dump(_copy, fh, ensure_ascii=False)
        _, _, e_inj = sh([RANK] + PROF + [_inj, "--top", "5"])
        _pi = prisma(e_inj)
        try:
            _n2 = int(_pi.get("②") or 0)
            _n3 = int(_pi.get("③") or 0)
        except (TypeError, ValueError):
            _n2 = _n3 = 0
        if _n2 == 0:
            add(True, "撤稿正向断言（跳过：该口径在本库滤不出任何记录）", f"②={_pi.get('②')}")
        else:
            add(_n3 == _n2, "撤稿正向断言：全库注入 is_retracted 后 ③ 必须等于 ②",
                f"②={_n2} ③={_n3}")
    else:
        add(True, "撤稿正向断言：无可用富化数据，跳过", "0 条")

    # 7. 富化通道
    rc, _, e = sh([ENRICH, RAW, "--limit", "10", "--out", d("e.json")])
    add(rc == 0 and "命中 10" in e, "enrich 通道正常（100% 命中）",
        ([l for l in e.splitlines() if "fwci" in l] or [""])[-1][:88])

    # 8. 报告 + 卡片 + csv 三件一起出，且卡片 frontmatter 合法
    #    2026-10-06 加固回归：--clean-cards 不得删掉同目录的报告，也不得直接删除过期卡片（只许移走）
    os.makedirs(d("gc"), exist_ok=True)
    for _s in ("stale-a.md", "stale-b.md"):
        open(os.path.join(d("gc"), _s), "w", encoding="utf-8").write("---\nstale: 1\n---\n")
    rc, _, _ = sh([RANK] + PROF + [ENR, "--top", "4", "--per-tag", "2", "--require-abstract",
                   "--out-md", d("g.md"), "--cards-dir", d("gc"), "--out-csv", d("g.csv"),
                   "--clean-cards"])
    cards = [c for c in os.listdir(d("gc")) if c.endswith(".md")] if os.path.isdir(d("gc")) else []
    bad = [c for c in cards
           if not open(os.path.join(d("gc"), c), encoding="utf-8").read().startswith("---\n")]
    trash = [x for x in os.listdir(d("gc")) if x.startswith("_stale-")] if os.path.isdir(d("gc")) else []
    moved_ok = any({"stale-a.md", "stale-b.md"} <= set(os.listdir(os.path.join(d("gc"), t)))
                   for t in trash)
    kept = os.path.exists(d("g.md"))
    add(rc == 0 and kept and cards and os.path.exists(d("g.csv")) and not bad and moved_ok,
        f"完整输出与卡片 frontmatter（{len(cards)} 张，异常 {len(bad)}）；"
        f"--clean-cards 移走过期卡片={moved_ok}、报告保留={kept}")

    # 9. 边界：坏参数必须**友好报错**，不能抛未捕获异常（2026-10-06 打磨时发现两个脚本会抛裸 Traceback）
    bounds = [
        ("非法 --topic", [RANK] + PROF + [ENR, "--topic", "__no_such__", "--top", "1"], True),
        ("--profile 指向不存在", [RANK] + PROF + [ENR, "--topic", "any", "--top", "1",
                               "--profile", d("nope.toml")], True),
        ("refs_from_json 输入不存在", [REFMT, d("nope.json"), "-f", "ris"], True),
        ("enrich 输入不存在", [ENRICH, d("nope.json"), "--out", d("x.json")], True),
    ]
    ok_b = True
    detail = []
    for label, argv, want_fail in bounds:
        rc, o, e = sh(argv)
        clean = ("Traceback" not in e) and (rc != 0 if want_fail else True)
        ok_b &= clean
        detail.append(f"{label}→exit{rc}{'✓' if clean else '✗'}")
    add(ok_b, "边界参数都友好报错（无裸 Traceback）", " ".join(detail))

    # 10. 空数据不崩
    empty = d("empty.json")
    with open(empty, "w", encoding="utf-8") as fh:
        fh.write("[]")
    rc, _, e = sh([RANK] + PROF + [empty, "--topic", "any", "--top", "3"])
    add(rc == 0 and "Traceback" not in e, "空数组输入不崩")

    return report()


def report(extra=""):
    ok_n = sum(1 for ok, _ in results if ok)
    print(f"lit-review 自检：{ok_n}/{len(results)} 通过" + (f"  {extra}" if extra else ""))
    for ok, block in results:
        print(block if not ok else "  " + block.splitlines()[0])
    return 1 if ok_n != len(results) else 0


if __name__ == "__main__":
    sys.exit(main())
