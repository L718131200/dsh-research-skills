# CHANGELOG —— lit-review 技能

> **用途**：让"改了什么、为什么改"有据可查。每次改动本技能（脚本 / 画像 / SKILL.md）都在这里记一行。
> **约定**：改脚本前先跑 `selftest.py` 留基线，改完再跑；提交信息写清"改了什么 + 为什么"。
> **分层**（2026-10-06 起）：领域知识在 `profiles/*.toml`，流程代码在 `scripts/`，二者不混。

---

## [未发布]

### 2026-10-06 · 续修：控制台编码统一 · arXiv 批量真正可用 · 低保留率告警 · 画像文档如实化

继上一轮修掉 #1/#3/#4 之后，本轮清掉另外四条实测确认的缺陷（报告 §8）：

- **#6 控制台编码不一致（中）**：原先只有 `lit_search.py` 给 **stdout** 设了 UTF-8，**stderr 与其余 6 个脚本**
  仍走 cp936 → SKILL.md 要求"看 stderr 的 PRISMA 数字链"，而那条链在 UTF-8 管道里正是乱码，`₂` 还会退化成
  字面量 `\u2082`。现 **7 个脚本统一对 `stdout`/`stderr` 做 `reconfigure(encoding="utf-8", errors="replace")`**。
  实测重定向后的 stderr 为合法 UTF-8：`画像：…｜口径 --topic any = 不限主题｜基准年 2026` 正常显示。
- **#8 `file://` 静默丢弃 arXiv ID（中）**：docstring 声称支持 arXiv ID，实测只解析出 DOI。
  现改为 ① 识别 `arXiv:2502.18427` / `2502.18427v2` 等形态并转成 `10.48550/arXiv.<id>`；
  ② `resolve_dois()` 加**三层回退 Crossref → OpenAlex → arXiv API**（arXiv 的 DataCite DOI 并非都被
  OpenAlex 收录：实测 `1706.03762` OpenAlex 404、arXiv API 200）；③ 未识别行改为计数警告，不再静默。
  实测 3/3 命中（crossref / openalex / arxiv 各一条）。
- **#9 默认口径静默滤掉 98%（中）**：不传 `--topic` 时默认取画像第一个口径，与本库不匹配时 `①125 → ②2`
  且 exit 0、零提示。现于 PRISMA ② 之后加告警：保留率 < 20% 时提示改用 `--topic any`。
  实测错配口径（1.6%）告警、匹配口径（93.6%）不告警。
- **#7 `[paths]` 是死配置（中）**：文档曾称"数据落点"、画像注释称"脚本按它定位数据"，实际 7 脚本零读取。
  **改为如实说明**（仅记录性元数据，产物落点由 `--out`/`--out-md`/`--cards-dir` 决定）。
- **#2 selftest 漏检「字段名写错 → 过滤空转」（高）**：`is_retracted` 被改名后撤稿过滤整条链路失效（③=0），
  而 selftest 仍报 **10/10 通过** —— 旧断言是 `③ is not None`，把"过滤空转"与"确实没有撤稿"混为一谈。
  现补**三层**：① `rank_papers.py` 读到"带其它 enrich 字段却缺 `is_retracted`"的记录时告警；
  ② `selftest.py` 断言 1b 查字段名一致性（有 fwci/百分位却无 is_retracted → FAIL）；
  ③ 断言 6b **注入式正向断言**（人为标 5 篇 `is_retracted=True`，③ 必须 ≥ 1），并让撤稿断言同时要求
  rank 未报缺字段。断言数 **10 → 12**。
  实测：好数据 12/12 exit 0；lit-verify 的 `bad/d1-retract-field-typo.json` 由"10/10 通过"变为
  **11/12、exit 1**（成功抓到）。

备份：各脚本 `.bak-2026-10-06-utf8`；另有 `lit_search.py.bak-2026-10-06-guardsrc`、
`rank_papers.py.bak-2026-10-06-guardpattern`。

### 2026-10-06 · 实测审计：修掉三处「静默失败」（退出码 0 但结果错）

**背景**：`<AUDIT_DIR>/lit-verify\report.md`（362 行实测，14 条缺陷）发现最危险的一类问题是
「名字写错 → 一切照常、exit 0、零警告」，与既有的"partial ≠ 查全"风险同源。

**改动**（均留 `.bak-2026-10-06-*` 备份）：
- `scripts/lit_search.py` · `fetch_all()` 加入口校验：`--sources` 出现未知源名（或解析后为空）→
  **exit 2 + 列出可用源**。原 `if s in SOURCES` 静默丢弃，全写错时返回 0 条却 **exit 0**（缺陷 #1，高）。
  `lit_batch.py` 复用该函数，一处修复覆盖两个入口。
- `scripts/rank_papers.py` · `load_profile()` 对画像**全部** `[topic]` 的 pattern 引用只**警告**；
  `main()` 对**实际选中的** `--topic` **硬校验**（名字不存在 → exit 2）。原 `PATTERNS.get(name)`
  静默 None → 该口径恒 0 条、exit 0（缺陷 #3，高）。只校验选中口径，避免别处坏口径连坐。
- `SKILL.md` · 布尔检索段重写（缺陷 #4）：旧文"`AND`/`OR`/`*` 都会让 OpenAlex 返 400"不准确——
  实测 `AND`/`OR`/`NOT`/括号**全 200**（被忽略或当普通词，`NOT` 反而放大集合），只有 `*`/`?` 触发 400；
  **引号精确短语在 OpenAlex/S2 真生效**（261,959 → 4,412），旧文却要求"不写引号"，白白浪费已有能力。
  另补 PS 5.1 传带引号检索式的正确写法 `'\"…\"'`（否则被拆成多参数 → argparse exit 2）。

**验证**：`--sources pubmed,arxiv` 与 `--sources openalex,crossrefs` → exit 2 + 明确可用源；
合法 `--sources openalex` → exit 0（8 条）；`--topic typo` / `--topic water-nodeg` → exit 2，
`--topic water` → exit 0（精选 12 篇）；`selftest.py` exit 0。

**未修（仍需处理，见报告 §8）**：selftest 抓不到"字段名写错→过滤空转"且会假红（#2/#5）；
stderr 走 cp936 致中文乱码（#6）；`[paths]` 是死配置（#7）；`file://` 只认 DOI、arXiv 行静默丢弃（#8）；
默认 `--topic` 与原库不匹配时静默滤掉 98%（#9）；`--validate` 59% 返回 null（#10）。

### 2026-10-06 · 通用化补完：课题身份进画像 + 数据落点配置 + 源统一 + 自检修复

**背景**：交接复核（架构 / 安全 / 验收三角色）发现"换课题 = 复制一份 profile、不改代码"当时**只部分成立** ——
主题口径 / 分桶 / 期刊权重确实已外置，但**课题身份**与 3 处工程细节仍写死在代码里。

**改动**：
- `profiles/co2-catalysis.toml`
  - `[meta]` 增 `namespace` / `direction_tag` / `direction_link`（卡片方向标签与双链目标由此决定）；
  - 新增 `[paths]` 段（root / library / library_full / pdfs / cards / notes）→ **数据落点也进画像**，
    落实"学术资源一律存 `<DATA_ROOT>/`"（用户约定）。
- `rank_papers.py`
  - 卡片方向与双链改由画像决定（原写死 `方向/MOF-CO2催化转化`、`[[MOF-CO2催化转化]]`）；
  - `CURRENT_YEAR` 由写死 2026 改为**系统年**，新增 `--year` 覆盖，基准年打进 stderr；
  - `find_profile()` 多份 profile 时优先 `profiles/default.toml`
    （原先直接报错 → "复制一份 profile" 会让所有省略 `--profile` 的示例命令集体失效）；
  - 删除死变量 `MOF_RE/CO2_RE/CAT_RE`（重构残留，易被误读为领域耦合）。
- `selftest.py`
  - **补 `import json`** —— 原缺失致 `json.load` 抛 `NameError` 被 `except Exception` 吞掉，
    断言 #1 的后半句"无 `is_retracted` 时不误报撤稿数"**永远不执行**，而界面仍显示 10/10 全绿；
  - `except Exception` 收窄为 `(OSError, ValueError)`；
  - `--tag` 断言的桶名不再写死"光催化"，改为**取 profile 的第一个分桶**（取不到则跳过并说明）→ 换课题后不再假红；
  - 新增 `--profile` 参数并透传给所有 rank 调用。
- `lit_batch.py`：默认源与 `lit_search.py` 统一（有 S2 key 则自动加 s2）。
  此前批量路径 `--sources` 写死两源 → "数据重建"实测日志是 `源: openalex,crossref`，与文档承诺不符。
- `SKILL.md`：修正 `-n` 默认值（`lit_search` 100 / `lit_batch` 200，原写"默认已调到 200"）；
  补 S2 源统一说明；换课题改为**可跑的三步** + `default.toml` 约定；画像字段补 `[meta]`/`[paths]`；断言数 8 → 10。

**验证（本次实测，命令可复跑）**：
- `selftest.py --json 首轮.json --enriched 首轮-enriched.json` → **10/10，exit=0**；
- **换课题实测**：复制 profile 到临时目录改 6 处（`name`/`label`/`namespace`/`direction_tag`/`direction_link`/一个 `[topic]` 段名）后
  `rank_papers.py <数据> --profile <新> --topic sodium --cards-dir <临时>` → exit=0，
  卡片含 `方向/钠电硬碳` 与 `[[钠电硬碳]]`，**旧课题名 0 出现** → "1 个新文件 + 0 行代码"成立；
- `py_compile` 四个脚本全部通过。

**（原）已知问题**：`--clean-cards` 会删掉同目录的报告 —— 已在本条目之后修复，见下一条。

### 2026-10-06 · 已修复：`--clean-cards` 会删掉同目录的报告（并改为移动而非删除）

- **现象**：`--cards-dir X --out-md X\精选报告.md --clean-cards` 时，报告先被写出、随后被清理逻辑删除
  （stderr 仍打印"已写入 …精选报告.md"，但文件已不在）。实测在构建 CO₂ 催化知识网络时踩到。
- **原因**：清理发生在写报告**之后**，判据是"目录里不属于本次结果的 .md"——报告本身必然不属于。
- **已修（2026-10-06）**：
  ① 清理判据排除 `args.out_md` / `args.out_csv` 指向的文件（原先是"报告必然不属于本次结果 → 必然被删"）；
  ② `--clean-cards` **不再直接删除**，改为移入 `<cards-dir>\_stale-<时间戳>\` 并写 `MOVED.txt`
     —— 卡片上可能已有人工补充的页码 / 逐字引文 / 条件矩阵行，误删不可恢复。
- **回归用例**：`selftest.py` 第 8 项已内置该场景（预置 2 个 stale 文件 → 断言被移走、报告保留）。

### 2026-10-06 · 启用 Semantic Scholar（key 到位）

- key 存于 `~/.dsh/.keys/s2-api-key.txt`，脚本自动把 s2 加入默认源（无需改代码）。
- 实测：三源并行后去重，s2 带来 OpenAlex/Crossref **没有的新近低被引文献**（覆盖更全）。
- 记录 s2 的三个特性：**单次上限 100**（脚本不分页）、**限速 1 req/s**（`-n 200` 三源 11.6s 未 429）、
  **会带入学位论文/书籍章节**（需纯净期刊集时用 `merge_libs.py --drop-non-article`）。
- 踩坑：key 手抄错一个字符（`I` 看成 `l`）导致 `x-api-key` 恒 403；匿名/Bearer 等其它头则是 429 ——
  **403 vs 429 的组合可用于判断"key 无效"还是"没带 key"**。

### 2026-10-06 · 领域知识外置为 profile（重构，行为等价）

**问题**：主题口径、分桶规则、期刊权重（约 130 行）原本硬编码在 `rank_papers.py` 里，
于是每次课题角度变化（MOF → CO₂ 催化、检索范围加入干重整/RWGS…）都必须改代码 ——
同一脚本被不同会话反复修改，而技能目录当时**没有版本控制**，改动既无 diff 也无法回滚。

**改动**：
- 新增 `profiles/co2-catalysis.toml`：承载主题口径（`[topic]`）、分桶（`[[buckets]]`）、
  期刊权重（`[[venue]]`）、基础正则（`[patterns]`）与字段作用域（`[scopes]`）。
- `rank_papers.py` 移除全部硬编码领域规则，改为 `--profile` 加载（不指定则用 `profiles/` 下唯一的 toml）；
  `--topic` 的取值也改为由画像决定（不再写死 choices）。
- 新增 `.gitignore` + git 仓库 + 本 CHANGELOG。

**等价性验证**（重构的硬要求）：用 10 条覆盖各分支的测试数据（MOF / 非MOF / en-dash 标题 /
撤稿 / 干重整 / 无摘要 / 无关…）跑 10 个参数组合，**逐字符对比重构前后的 stdout、PRISMA 数字、
markdown 报告与 csv** —— 全部一致。

**过程中抓到 1 个真 bug**：搬 `VENUE_WEIGHTS` 时漏了 `re.I`，导致 `^nature$` 匹配不上 "Nature"，
所有期刊权重退化为 1.0，`--sort score` 结果全变。**单看代码很难发现，是等价性对比抓出来的。**

**回滚**：`scripts/rank_papers.py.bak-2026-10-06-preprofile`。

---

## 历史（2026-10-05，纳入版本控制前的记录，凭交接文档回溯）

- **建链**：`lit_search.py`（单查询多源）→ `lit_batch.py`（批量+去重）→ `refs_from_json.py`（换格式不重复联网）
  → `rank_papers.py`（自动挑重点）→ `enrich_papers.py`（OpenAlex 计量字段）→ `merge_libs.py`（并集去重）
  → `selftest.py`（语义自检）。
- **`fmt_ris` 不再输出 `N1`**：Zotero 的 RIS translator 会把 `N1` 变成子笔记，每导入一篇多一条垃圾笔记。
- **`rank_papers.py` 修若干静默 bug**：`--tag` 结果混入无关方向（补足 `--top` 时用了全量池）；
  PRISMA 第②步数字随叠加过滤器漂移；卡片目录残留旧文件导致"报告 14 篇、目录 22 张"。
- **撤稿硬过滤**：`is_retracted`，且必须排在 `--require-abstract` 之前，否则计数失真。
- **主题正则容忍 Unicode 破折号**：只写 `[-\s]?` 匹配不到 `Metal–Organic Framework`（en-dash U+2013），
  实测少召回 17 篇，连撤稿文献都被漏过。
- **默认排序改为原始被引**：Thelwall & Jiang (2025) 用 97,816 篇 REF 文章证实原始被引至少不劣于
  各类领域归一化指标；原先自造的加权公式被降级为可选（`--sort score`），并在报告里显式标注无依据。
- **SKILL.md 补上缺失的"筛选"环节**：原流程只有「检索 → 取全文 → 成稿」，跳过了最要紧的挑重点，
  导致每次调用都容易把上千篇清单甩给人。
