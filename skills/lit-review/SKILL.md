---
name: lit-review
description: 学术文献调研全流程：PICO 拆题 → 跨源（OpenAlex/Crossref/Semantic Scholar）并行检索去重 → 自动从上千篇里挑重点（主题过滤＋子方向分桶＋被引速度，输出精读清单与 Obsidian 双链卡片）→ 按被引/年份筛经典与前沿 → 引文追踪（滚雪球）→ 校验 DOI → APA/IEEE/BibTeX/RIS 引用 → 带页码引用的综述。（可选）机构订阅库导航。当任务涉及文献调研、综述、系统综述/PRISMA、related work、研究现状、查全率、从海量结果里挑重点/选必读/给几篇经典、参考文献整理、BibTeX/RIS/Zotero 导出、文献计量/共被引、引文追踪、idea 可行性评估、选方向、MinerU 全文精读时使用。
disable-model-invocation: true
---

# 学术文献调研（lit-review）

**本技能管「怎么查、查什么、怎么成稿」**。抓某一篇的全文交给 `paper-search`；底层网页抓取交给 `web-research`。

## 最小可跑示例（0 → 一份精读清单）

前提：`python` 在 PATH；**本机无 bash**，示例一律 **Windows PowerShell 5.1**（禁用 PS7 语法）；参数含空格时用 `'…'`——PS 5.1 会吃掉内层双引号。下文沿用这里的 `$S`。

```powershell
$S = '<SKILLS_DIR>\lit-review\scripts'
python "$S\lit_search.py" "metal-organic framework water stability adsorption" -n 200 -f json --out 首轮.json
python "$S\enrich_papers.py" 首轮.json --out e.json --drop-retracted
python "$S\rank_papers.py" e.json --topic co2 --top 14 --per-tag 3 --require-abstract --out-md 精选.md --cards-dir 文献卡片
```

## 流程（五步）

### 第 1 步：把课题拆成可检索的问题（PICO）

模糊的"MOF 除水"没法直接检索。先拆：

| 要素 | 含义 | 例（食品级 CO₂ 除水） |
|---|---|---|
| **P**opulation / Problem | 对象、体系 | 食品级 CO₂ 气流、痕量水 |
| **I**ntervention | 方法、材料 | MOF 吸附剂、成型体 |
| **C**omparator | 对照 | 分子筛、活性氧化铝 |
| **O**utcome | 指标 | 出水 < 10 ppm、选择性、再生性 |

再扩同义词与上下位词（**这一步决定检索质量**）：

```
MOF / metal-organic framework / porous coordination polymer / MOF-801 / UiO-66
除水 / dehydration / water removal / drying / moisture / trace water / ppm-level H2O
食品级 CO2 / food-grade CO2 / beverage-grade CO2 / CO2 purification
```

再拼**布尔检索式**（`AND` 收窄、`OR` 扩同义、`NOT` 排除、`*` 截断、短语加引号），只用于**数据库网页端**（WoS / ScienceDirect / 知网），例如
`("metal-organic framework*" OR MOF) AND (dehydration OR "water removal" OR "trace water") AND CO2`；字段标签与完整规则见 `wos-research` 技能。中文课题**同时准备英文检索式**。

> ⚠️ **脚本不做语法解析，检索式原样透传给三个源，而三源解释完全不同**（实测 2026-10-06）：
> **精确短语 `"…"` 是有效的**（OpenAlex 命中 261,959 → **4,412**，S2 也认）；**`AND`/`OR`/`NOT`/括号只有 S2 真执行**，
> OpenAlex 忽略操作符或当普通词（`MOF AND water` 与 `MOF water` 命中数**完全相同**；`NOT` 反而放大集合），
> Crossref 一律不认（`MOF AND water` 与 `MOF water` 的 total 恒为 5,203,908，**无区分度**）。
> **`*` / `?` 会让 OpenAlex 直接 HTTP 400**（`Wildcards (* or ?) require exact (no-stem) search`）—— **这才是 400 的真实来源**。
> ⇒ 自由文本关键词最稳；**要固定短语就加双引号**（确有收益）；**要真布尔检索请用 WoS/ScienceDirect 网页端**，或直接调 OpenAlex 的 `filter=title_and_abstract.search:`。

### 第 2 步：多源并行检索（脚本已完成）

```powershell
python "$S\lit_search.py" "metal-organic framework water stability adsorption" -n 200
```

**怎么给词**：3–6 个核心英文关键词，空格分隔，别写 `AND`/`OR`/括号（无效果或反被稀释）；**要固定短语就加双引号**（OpenAlex/S2 真生效）。实测 `metal-organic framework water stability adsorption` 高相关；词堆太多（`MOF dehydration trace water carbon dioxide`）会混入磁性 MOF、粘土吸附甲烷等噪音。
> PS 5.1 传带引号的检索式须写成 `'\"metal-organic framework\" \"water stability\"'`（单引号包整串＋`\"` 转义）；直接写 `"a b" "c d"` 会被拆成多个参数 → argparse 报 `unrecognized arguments`、**exit 2**（不是静默错结果）。

**`-n` 是效率关键**：`lit_search.py` 默认 **100**、`lit_batch.py` 默认 **200**。实测同一检索词 `-n 15` 只得 17 条；`-n 200` 得 126 条，前两条即被引 2661 / 2175 的奠基综述。

默认源 = `openalex,crossref`；**检测到 S2 key 就自动把 s2 加进默认源**（环境变量 `SEMANTIC_SCHOLAR_API_KEY` / `S2_API_KEY` 优先，其次 `~/.dsh/.keys/s2-api-key.txt`、`~/.dsh/.keys/s2-api-key.txt`）；**无 key 时默认只跑两源**，此时 s2 匿名调用基本恒返 429，等于该源不可用。申请入口 <https://www.semanticscholar.org/product/api>。

| S2 特性 | 影响 |
|---|---|
| 单次上限 100 条，且脚本不做 S2 分页 | 大 `-n` 时 s2 贡献封顶 100（OpenAlex 为 200） |
| 限速 1 req/s（跨端点累计） | 别并发跑多个检索；`-n 200` 三源实测 11.6s 未触发 429 |
| 会带入学位论文 / 书籍章节 | 要纯净期刊集用 `merge_libs.py <out> <inputs...> --drop-non-article`（按 `type` 判定；`out` 与 `inputs` 是**位置参数**） |

**单查询有上限，摸清一个方向要靠多组关键词**——用 `lit_batch.py` 一次跑完再合并去重（实测 5 组关键词约 100 秒合并出 **400 篇唯一文献**，跨查询重叠仅 30 篇，说明子方向互补）：

```powershell
# queries.txt 每行一个检索词（# 开头为注释）
python "$S\lit_batch.py" queries.txt -n 200 --min-citations 10  -f markdown --out 全景.md
python "$S\lit_batch.py" queries.txt -n 200 --min-citations 100 --published-only -f ris --out 经典.ris
```

先跑宽检索建全景，再跑"经典"与"前沿"：

```powershell
python "$S\lit_search.py" "MOF water stability" --min-citations 100 --published-only -n 200   # 经典
python "$S\lit_search.py" "MOF water stability" --min-year 2023 -n 200                        # 前沿
python "$S\lit_search.py" "MOF water stability" --oa-only -n 200                              # 能立刻拿全文的
```

**别只看前几条**：`meta.mjs`（`paper-search`）能给同主题的 `oa` 直链。

### 第 3 步：从上千篇里挑出重要的几篇（别把清单甩给人）

宽检索一跑就是上千篇（实测 6 组关键词 → 去重后 **1369 篇**），**没有人要读几千篇**。调用者的职责是**把重要的挑出来并给出理由**：

```powershell
python "$S\rank_papers.py" 首轮.json --top 14 --per-tag 3 --require-abstract --out-md 重要文献精选.md --cards-dir 文献卡片
python "$S\rank_papers.py" 首轮.json --tag 光催化 --min-year 2023 --top 10 --out-md 光催化.md
python "$S\rank_papers.py" 首轮.json --topic co2 --top 16 --per-tag 3 --out-md CO2全景.md
```

`--topic` 口径（默认 `mof`，与旧行为一致）：`mof`＝MOF×CO₂×催化｜`co2`＝CO₂×催化，**不限材料**（做"某条反应路线"全景调研用）｜`co2-nomof`＝排除 MOF/ZIF｜`any`＝不过滤。

**默认排序 = 原始被引（`--sort cited`）**，有依据：Thelwall & Jiang (2025) 用 97,816 篇 REF 文章证实**原始被引至少不劣于各类领域归一化指标**（见「选文献的方法学依据」）。可换 `fwci`（OpenAlex 领域加权影响力）、`velocity`（年均被引，挖新星）、`score`（自造启发式综合分，**无文献依据**，报告里带警告）。

**三个参数别漏**：
- `--year <基准年>`：默认取系统年，影响"新近性 / 被引速度"与报告里的年均被引——做旧年份课题的报告必须显式给，否则数字按今年算。
- `--weights 0.35,0.25,0.25,0.15`：`score` 的四路权重（经典性,被引速度,期刊权重,新近性），只在 `--sort score` 下有意义。
- `--clean-cards`：清理 `--cards-dir` 里的历史卡片。⚠️ 早期版本曾**误删同目录的报告文件**，现已改成把不属于本次结果/报告/csv 的 `.md` **移入 `_stale-<时间戳>/`**；即便如此也要先确认该目录是**卡片专用目录**。

脚本自动做四件保证质量的事：
① **主题过滤**（口径由 `--topic` 决定；正则**必须容忍 Unicode 破折号**——`Metal–Organic Framework` 用 en-dash U+2013，profile 里以 `{dash}` 引用；初版写 `[-\s]?` 实测少召回 17 篇）；
② **撤稿硬过滤**（`is_retracted`，需先跑 `enrich_papers.py`；实测这 1369 篇里就有 2 篇撤稿。**必须排在 `--require-abstract` 之前**，否则撤稿篇因无摘要先被删、PRISMA 计数失真）；
③ **子方向分桶**（综述 / 电催化 / 光催化 / 加氢制燃料 / 重整制合成气 / 环加成 / 理论计算 / 其他），每桶至少出几篇，保证是覆盖各方向的骨架而不是清一色热点；文献类型优先用 OpenAlex 的权威 `type`，**不要用正则猜"综述"**；
④ **同一第一作者限流**（默认 2 篇），防止单一团队刷屏。

**先富化再排名**（推荐）：`enrich_papers.py 首轮.json --out 首轮-enriched.json --drop-retracted` 批量补 `is_retracted` / `type` / `is_oa` 等字段（按 DOI 分批查 OpenAlex，只读可重复），再喂给 `rank_papers.py`。

`--cards-dir` 为每篇产出一张 **Obsidian 卡片**：YAML frontmatter（`citekey/year/venue/doi/cited/score/tags`）+ 摘要 + `[[双链]]`，末尾「我的提炼」**故意留空**——**脚本负责筛选，调用者负责提炼**：读完选出的十几篇，逐条写「核心贡献 / 关键数据 / 与本课题的关系」。

**换格式不要重复检索**——`refs_from_json.py` 从同一份 JSON 离线派生：

```powershell
python "$S\refs_from_json.py" 首轮.json -f ris      --sort none --skip 3 --out 待导入.ris
python "$S\refs_from_json.py" 首轮.json -f markdown --min-citations 50 --top 60 --out 精读清单.md
```

> ⚠️ **导入 Zotero 前必读**（实测两个坑）：① RIS 里**不能有 `N1` 字段**——Zotero 的 RIS translator 会把它变成子笔记，每篇多一条垃圾笔记（`fmt_ris` 已修）；② 调 `POST /connector/import` 必须带**唯一的 `?session=<随机串>`**——Zotero 自身会让每个进程只能成功导入一次（第二次起 409）。导入目标是「Zotero 当前选中的分类」，不选则进 My Library 根。

### 第 4 步：拿到全文再读

元数据不含正文，正文走 `paper-search`（库入口、机构订阅实测状态、全文抓取一律看它）：

1. 有 `oa` 直链 → 直接下载；2. 没有 → 查机构订阅库（**前提：VPN / EasyConnect 在线**，入口见 `paper-search`）；3. 下载后 → `read_pdf`，或用 `render.py` 渲染成图后多模态读。

> ⚠️ **`read_pdf` / `async_parse_pdf` 需要先起 MinerU 栈**：`paper-search\scripts\start-mineru-stack.cmd`（重启电脑后需重跑一次）。
> **本机此刻 18000 / 18002 端口未监听 → 直接调用会失败**（别误判成 PDF 损坏）；没有栈时改用 `render.py` 渲染 PNG + `read_image`。

### 第 5 步：成稿

综述不是摘要堆砌。推荐结构：

```
1. 研究背景与问题（为什么值得研究）
2. 技术路线分类（按机制/材料体系分组，而不是按时间罗列）
3. 关键进展与代表工作（每类 2-3 篇代表 + 原文页码引用）
4. 争议与未解问题（互相矛盾的结论要点出来）
5. 趋势与本研究切入点
```

引用与格式：

```powershell
python "$S\lit_search.py" "MOF dehydration" -n 200 -f bibtex --out refs.bib   # LaTeX
python "$S\lit_search.py" --doi 10.1016/j.jtte.2026.04.001 -f apa            # 单篇
python "$S\lit_search.py" file://refs.txt -f ris                             # 批量导 Zotero/EndNote
```

支持格式：`markdown` `apa` `ieee` `bibtex` `ris` `json`。`--validate` 用 HEAD/GET 探测 doi.org 兜底防幻觉引用；`doi_ok: null` = **无法判定**（出版商拒 HEAD 或超时都落这里），只有明确 404 才是 `false`。

---

## 选文献的方法学依据（**别自造指标**）

排序参数可以随便调，但「按什么排」不该拍脑袋：

### 1. 引文指标：原始被引已经够好，别过度归一化

Thelwall & Jiang (2025, *JASIST*；arXiv:2502.18427)：**97,816 篇 REF2021 文章**、8,704 组相关、以 ChatGPT 评分 + 专家评审为金标准，结论是**原始被引至少和几乎所有领域归一化指标一样好，单年甚至更好**。

⇒ **主排序用原始被引，不做 log 压缩**（压缩会抹掉高被引的区分度；本技能初版犯过这个错）。`fwci` 等归一化指标只作**并排展示的补充证据**，不混进权重。

### 2. 必做的质量过滤（初版漏掉，属隐患）

| 字段 | 为什么必过滤 |
|---|---|
| `is_retracted` | **撤稿文献**。不过滤会引用已撤稿的工作——硬伤，不是排序偏好 |
| `type` | OpenAlex 直接给 `article`/`review`/`paratext`，**别用正则猜"综述"** |
| `is_oa` / `best_oa_location.pdf_url` | 有直链就能立刻拿全文，省下机构库那一轮 |

### 3. 流程：可审计比算法更重要（PRISMA）

筛选过程必须能报出**每一步的数字**：`检索（各源命中数）→ 去重 → 主题过滤 → 类型/撤稿过滤 → 精读候选 → 纳入`。这就是 PRISMA 2020（Page et al., *BMJ* 2021;372:n71）流程图的实质。写综述时**要能给出这条数字链**，而不是只说"我查了很多"；`lit_batch.py` 与 `rank_papers.py` 的 stderr 已在打印它，**别丢掉**。

### 4. 补检：引文追踪（snowballing）

关键词检索必然有遗漏，成熟做法是**滚雪球**（Wohlin, EASE 2014）：**后向**从种子文献的参考文献找（OpenAlex `referenced_works`）、**前向**找引用它的文献（`filter=cites:<work-id>`）。从已选的十几篇种子各滚一轮，通常比再加几组关键词更有效。
### 5. 知识网络与专业工具

要成体系而不是一列清单，用文献计量的成熟手段：**共被引聚类**（CiteSpace / VOSviewer）、**突发检测**（Kleinberg, KDD 2002）、**引文编年图**（HistCite）、**主路径分析**（Hummon & Doreian 1989）。本技能暂时只做到"分方向 + 双链卡片"，**这是起点不是终点**。
SLR 的标题摘要筛选另有**主动学习**工具：**ASReview**（van de Schoot et al., *Nature Machine Intelligence* 2021，开源、可本地跑）、Rayyan、Covidence；本机**尚未评估安装**，引入前用 `rank_papers.py` 的确定性评分即可。

## 质量分级（别把预印本当定论）

| 类型 | 标记 | 可信度 |
|---|---|---|
| 期刊/会议正式发表 | `[Published]` | 经同行评审 |
| arXiv / bioRxiv 预印本 | `[arXiv]` | **未经同行评审**，结论视为暂定 |

`--published-only` / `--preprint-only` 分开筛；写综述时**预印本要显式标注**。

---

## 检索画像（profile）：**换课题不改代码**

**这一层专门放易变的领域知识**（主题口径、分桶规则、期刊权重），与流程代码分离：`profiles/*.toml` ← 换课题只改这里；`scripts/*.py` ← 只在修 bug / 加通用能力时动。

```powershell
python "$S\rank_papers.py" 首轮.json --topic co2 --top 30     # 用默认画像（profiles/ 下唯一的 .toml）
# 换课题三步（全程不改代码）：① 复制画像 ② 改 [meta] 与 [topic.新名] ③ 用 --profile + --topic 跑
Copy-Item "$S\..\profiles\co2-catalysis.toml" "$S\..\profiles\my-topic.toml"
#   ⚠️ 复制后必须把 [topic.co2] 等段名改成你要用的口径名（如 [topic.my-topic]），否则 --topic my-topic 报 exit=2
python "$S\rank_papers.py" 首轮.json --profile "$S\..\profiles\my-topic.toml" --topic my-topic
# 多份 profile 并存时，把默认的那份另存为 profiles\default.toml
```

画像里能改：`[meta]` 课题身份（`namespace` / `direction_tag` / `direction_link`，决定卡片方向标签与双链目标）、`[patterns]` 基础正则（可用 `{dash}`）、`[scopes]` 正则扫哪些字段、`[topic.*]` 口径（require/exclude，**名字必须存在于 `[patterns]`**，否则该口径 exit=2）、`[[buckets]]` 分桶与 `priority`、`[[venue]]` 期刊权重。

> ⚠️ `[paths]`（root/library/library_full/pdfs/cards）**目前只是记录性元数据，7 个脚本没有一处读取它**（实测 2026-10-06）——产物实际落点一律由 `--out` / `--out-md` / `--cards-dir` / `--out-csv` 决定。想让产物进 `<DATA_ROOT>/`，**必须显式传这些参数**，改画像不会自动生效。

> 这一层是 2026-10-06 重构出来的：规则原先硬编码在 `rank_papers.py`（约 130 行），每换一个课题角度就得改代码，而技能目录当时没有版本控制，改动既无 diff 也无法回滚。
> ⚠️ 画像里的正则必须用 TOML 的**单引号字面字符串**（`'...'`）：双引号是"基本字符串"，`\s` 这类转义会直接报错。

## 改完脚本先跑自检（`selftest.py`）

> **本技能已纳入 git**（`git -C <SKILLS_DIR>\lit-review log`），改动请记 `CHANGELOG.md`，写清"改了什么 + 为什么"。

最危险的失败**不是崩溃，而是静默错误**：参数被忽略、数字算错、字段没生效——**退出码仍是 0**。所以改完脚本先跑自检（只读、写系统临时目录，**不只查退出码还断言输出语义**）：

```powershell
python "$S\selftest.py" --json 首轮.json --enriched 首轮-enriched.json
# 多份 profile 并存时加 --profile 指定（同时用它取"第一个分桶名"做 --tag 断言）
```

最易静默失败的 4 项（共 10 项，其余见 `selftest.py`）：

| 断言 | 为什么要有它 |
|---|---|
| `--tag X` 结果**每条都真含 X** | 首轮自检抓到的 bug：补足 `--top` 时用了全量池，把无关方向的文章塞了进来 |
| PRISMA 第②步不随叠加过滤器变化 | 数字会漂移的审计链等于没有（②=主题过滤后，④=叠加其它过滤后） |
| 撤稿默认拦截、`--keep-retracted` 放行 | 一个是安全默认，一个是显式豁免，两者都要能验 |
| `enrich` 通道 100% 命中 | 字段名写错会让**每个批次**静默 400（`is_oa` → 应为 `open_access`） |

其余 6 项（未富化数据不崩 / 六种格式都出文件 / 四种排序各出结果 / 报告+卡片+csv 与卡片 frontmatter 合法 / 4 个坏参数友好报错 / 空数组不崩）见 `scripts\selftest.py`。

## 能力边界（做不到什么）

| 做不到 | 替代做法 |
|---|---|
| 不支持布尔式检索（`AND`/`OR`/`*`） | 交自由文本关键词；布尔式只用在 WoS 等网页端 |
| 无 S2 分页，单源封顶 100 | 多组关键词 + `lit_batch.py` 提高覆盖 |
| Crossref 不给被引数，total 无区分度 | 被引口径以 OpenAlex / S2 为准 |
| 拿不到付费全文 / 不覆盖中文库 | 交给 `paper-search`（OA 直链 / 机构库 / 文献传递）；中文走知网 |
| 引文追踪只教方法、未自动化 | 手工用 OpenAlex `referenced_works` / `cites:` 滚雪球 |
| **不能声称"查全"** | 只报 PRISMA 数字链与各步口径 |

## 会静默失败的地方（退出码 0 也可能是错的）

| 现象 | 真相 |
|---|---|
| 布尔式传给 `lit_search.py` | OpenAlex/Crossref 不报错，命中数被**稀释虚增**，看着"查到了"其实是噪音 |
| `--require-abstract` 排在撤稿过滤之前 | 撤稿篇因无摘要先被删，PRISMA 计数失真 |
| `enrich_papers.py` 字段名写错 | 每个批次静默 400，字段全空但退出码 0 |
| 改 `scripts/` 后行为没变 | 只有改 `SKILL.md` 才热更新（见文末） |
| 报告里"年均被引"不对 | 忘记给 `--year`，脚本按系统年算 |
| PowerShell 里 stderr 显示为红色 | 进度写 stderr、结果写 stdout（刻意设计）；**判断成功看有没有结果正文**，别被红色或 `$LASTEXITCODE` 误判 |

---

## 硬约束

1. **别编造引用**：每条引用必须有 DOI 或可解析链接，用 `--validate` 兜底。
2. **中文文献走知网**，开放源覆盖不到——别用英文源搜"金属有机框架"然后声称查全了。
3. **VPN 掉线时机构库全部失效**：先确认 EasyConnect 在线（`Get-NetAdapter` 看 Sangfor VNIC）。
4. **沙箱受限模式会误导网络诊断**：`workspace-write` 下 pwsh 的 schannel TLS 全挂（`SEC_E_NO_CREDENTIALS`），看着像全站不通；连通性用 python 或浏览器方式判断（详见 `web-research`）。
5. 尊重出版商条款与学校许可范围，**不批量下载**、不绕过付费墙。

## 故障排查

| 症状 | 处置 |
|---|---|
| 某源失败 / 超时 | 单源超时正常，其余源仍会返回；换 `--sources` 重试 |
| Semantic Scholar 429 | 免费额度 1 req/s：稍后重试，或 `--sources openalex,crossref` 暂降为两源 |
| 结果的 DOI 打不开 | 用 `--validate` 过滤；或去出版商站点搜标题 |
| `read_pdf` 连不上 / 解析报错 | **先跑 `paper-search\scripts\start-mineru-stack.cmd`**（18000/18002 未监听时必失败）；无栈时用 `render.py` + `read_image` |
| 机构库超时 / 要验证 | 切有头 Edge 路径（`paper-search` 技能），人工过一次 |
| 中文文献查不到 | 直接去知网（有头 Edge + 人工验证） |
| 需要页码引用 | `read_pdf`（MinerU）拿块级 ID，或 `render.py` 渲染后人工核对页码 |

## 维护须知

**只有改 `SKILL.md` 才热更新**；改 `scripts/`、`profiles/`、`CHANGELOG.md` **不会**（需另开新会话才会被读到）——"改了没生效"先查这里。
