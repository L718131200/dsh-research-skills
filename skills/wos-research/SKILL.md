---
name: wos-research
description: Web of Science 专线检索与科研调查。用 mcp__wos__* 工具检索 WoS Core Collection（元数据 + 被引次数），构造高级检索式（TS/TI/AU/SO/DT/OG/PY），按被引筛经典、按年份筛前沿，判断期刊是否被 SCI/SSCI/AHCI 收录，并与其他来源协同去重。当任务涉及 Web of Science、WoS、WoS Starter/Expanded API、mcp__wos__、入藏号/UID、SCI/SSCI/ESCI 收录查询、JCR/分区、被引次数、高被引经典文献、机构发文统计、需要权威元数据的文献调研时使用。
disable-model-invocation: true
---

# Web of Science 检索与科研调查（wos-research）

本技能只负责 **WoS 专线**。分工：`lit-review` 管方法论（PICO）、跨源去重、引用格式化与成稿；`paper-search` 管拿全文；`web-research` 管通用网页抓取。

**该用 WoS 而不是开放源**：要**被引次数**（WoS 口径是学科通行标准）｜要**收录判定**（SCI/SSCI/AHCI/ESCI 只有 WoS 说了算）｜要**机构口径**统计（`OG=`）。反过来，**广覆盖/非英文/预印本**用 `lit-review` 的 `lit_search.py`，**中文文献**走知网。

## 一、工具（下表均带 `mcp__wos__` 前缀）

| 工具 | 用途 | 关键参数 |
|---|---|---|
| `search_webofscience` | **主力**检索 | `query`(必填)、`maxResults`(1-100，默认10)、`sortBy`(`relevance`\|`date`\|`citations`)、`sortOrder`、`year`、`apiProduct`(默认`starter`) |
| `get_paper_by_doi` | 按 DOI 聚合多源 | `doi`、**`platform`(`arxiv`\|`webofscience`\|`scihub`\|`all`)**，用 `all` 最省轮次 |
| `get_citations` | 取被引 | **只有 `doi` 与 `forceRefresh`，没有 `title`** |
| `get_webofscience_related_records` | 引文/被引/相关记录 | `uid`、`relation`(`references`\|`citing`\|`related`)；需 Expanded key，**本机未配置，会报错** |
| `search_papers` / `get_platform_status` | 跨源检索 / **排障首选** | `query`、`platform` / `validate` |
| 其余 | arXiv/PubMed/bioRxiv/medRxiv/Crossref/Springer/Scopus 等 | `get_platform_status` 实测 **16 平台 / 23 工具** |

实测 `maxResults=100` → 返回 **100 条**，合法，但**跨页总量要自己分批**。

## 二、最小可跑示例

前置：`mcp__wos__*` 已挂载，key 在 `~/.dsh/.keys/wos-apikey.txt`；先跑 `get_platform_status` 自检。

```
1) mcp__wos__search_webofscience
     query: 'TS=(("metal-organic framework*" OR MOF) AND (water OR moisture) AND adsorption)'
     sortBy: "citations", sortOrder: "desc", maxResults: 25
2) 读被引  逐条看顶层 citation_count
3) 取详情  get_paper_by_doi  doi: "<Doi>", platform: "all"
4) 引文链  uid = 该条 paper_id → get_webofscience_related_records（需 Expanded）
```

**返回结构实测样例**（2026-10-06 单条节选）：

```json
{"paper_id":"WOS:000123456700001","title":"...","doi":"10.1021/xxx","year":2024,
 "journal":"JOURNAL OF ...","volume":"81","issue":"2","pages":"215-228","authors":["..."],
 "categories":"Article; Meeting",  // 实际是 doctype，不是学科分类
 "citation_count":37,              // ← 被引数看这个顶层字段（无 timesCited / citations[]）
 "abstract":"","references":[],    // Starter 恒为空字符串 / 空数组
 "extra":"{\"uid\":\"WOS:000123456700001\",\"doctype\":\"Article\",\"abstractAvailable\":false,\"wosLinks\":{\"record\":\"…\",\"citingArticles\":\"…\",\"references\":\"…\",\"related\":\"…\"}}"}
```

- **不存在** `timesCited`、`citations[]`、`metadata`；总量只看首行 `Found N Web of Science papers.`。
- `extra` 是 **JSON 字符串**，需二次解析；`paper_id`（`extra.uid` 同值）= WoS 入藏号 UID。

## 三、高级检索式构造

检索式**不是自由文本**，是 `字段标签=值` 表达式。

| 标签 | 含义（写法见下方组合规则） |
|---|---|
| `TS` | **主题**（标题+摘要+关键词+Keywords Plus）—— 最常用 |
| `TI` / `AU` / `AI` | 标题 / 作者 / 作者标识（ResearcherID·ORCID） |
| `SO` / `IS` | 期刊来源名 / ISSN·ISBN（含空格的期刊名整体加引号） |
| `PY` / `FPY` / `DOP` | 出版年（含 early access）/ 最终出版年 / 出版日期范围 |
| `DT` / `OG` | 文献类型 / **机构名**（含名称变体） |
| `DO` / `UT` / `PMID` / `VL` / `PG` / `CS` | DOI / 入藏号 UID / PubMed ID / 卷 / 页 / 期，如 `UT=WOS:000222526200005` |

```
AND 收窄  TS=(MOF AND dehydration)      OR 扩同义  TS=("metal-organic framework*" OR MOF)
NOT 排除  TS=(MOF NOT composite)         * 截断    adsorb* -> adsorption, adsorbent
? 单字符  wom?n                          "..." 短语 "food-grade CO2"
( ) 分组  TS=((MOF OR "metal-organic framework*") AND (water OR moisture))
```

- 标签**只作用于紧随其后的括号/短语**，多字段用 `AND` 连接：`TS=(MOF) AND PY=2020-2024 AND DT=Article`。
- `OG=` 值里含布尔词（AND/NOT/NEAR/SAME）时必须加引号：`OG=(Japan Science "and" Technology Agency)`。
- **值与短语含空格时整体加引号**：`SO="JOURNAL OF ..."`，否则收录判定会因语法失败。
- 取经典 = `sortBy: "citations"`；取前沿 = `sortBy: "date"` 或加 `PY=2023-2026`。**不给 `sortBy` 时实测会返回 1997 年这类无关旧文献**。

本机主力课题（MOF 食品级 CO₂ 除水）可直接用：`TS=(("metal-organic framework*" OR MOF OR "porous coordination polymer*") AND (dehydration OR "water removal" OR "trace water" OR moisture OR drying) AND ("carbon dioxide" OR CO2))`

## 四、四个典型工作流

1. **经典（高被引）**：用 §二 的检索式 + `sortBy: "citations", sortOrder: "desc", maxResults: 25`；按顶层 `citation_count` 挑最高的若干，再用 `get_paper_by_doi(platform: "all")` 拿详情。
2. **前沿（近三年）**：同 §二 检索式 + `year: "2023-2026"` 或 `sortBy: "date"`；新文献被引必然低，**别用被引过滤前沿**。
3. **收录判定**：`query: 'SO="<期刊名>" AND PY=2024', maxResults: 1` —— 有该刊近年文章即**被 Core Collection 收录**；查 edition 走 WoS 网页版或 JCR，Starter 只给 `journalCitationReport` 跳转链接。
4. **机构统计**：`'OG="the author's institution" AND TS=(metal-organic framework*) AND PY=2020-2026'`；`OG=` 会同时命中机构名**变体**。

## 五、能力边界与"会静默失败"

**能拿到**：标题、作者、来源刊、年卷期页、DOI、`citation_count`（顶层整数，Starter 实测**有**）、`paper_id`（入藏号 UID）、`extra.wosLinks.*` 跳转链接与顶层 `url`。
**拿不到**：引文/参考文献明细（`references` 恒空）、**摘要**（`abstract` 恒为 `""`、`abstractAvailable:false`）、影响因子分区与期刊排名、全文（走 `paper-search`）。

`wosLinks.citingArticles` / `references` 是 **URL，不是数据**。要引文明细：有 Expanded key → `get_webofscience_related_records`；没有 → WoS 网页版或 OpenAlex。**本机 Expanded 未配置**（`get_platform_status` 显示 `missing`）。

会静默失败（不报错但结果不对）：

- 读 `timesCited` / `citations[].count` / `metadata.total` → 字段**不存在**，只会拿到空值。
- 不写 `sortBy` → 可能返回无关旧文献；`maxResults=100` 后当"拿全了" → 一次调用 ≠ 总量。
- 把 `abstract` 空串当成"这篇没摘要" → 那是 Starter 能力边界，不是文献属性；要摘要走 OpenAlex/S2 或 `get_paper_by_doi`。
- 给 `get_citations` 传 `title` → 无此参数，调用无效。
- 浏览器/脚本侧的坑（`cmd /c` 包装、`fetch-page.mjs` 无 `--out`、`Stop-Process` 假清理）见 `web-research`。

## 六、硬约束与护栏

1. **禁用 Sci-Hub**：`search_scihub` / `check_scihub_mirrors` 默认关闭（`enabled=false`），不要调用或开启；全文走 `paper-search` 合法路径。
2. **保持 `discoverAccess: false`**（默认）：设为 true 会抓外部页面并可能引导到付费回退通道。
3. **配额**：机构成员档 5 req/s、5,000/天；Trial 档 1 req/s、50/天。不要循环批量刷——**单用户交互式检索**；大批量统计先用首行 `Found N` 判断规模。
4. **不编造引用**：每条引用必须有 WoS UID 或 DOI，用 `get_paper_by_doi` 复核。
5. **别声称"查全了"**：WoS 以期刊为主、英文偏重、收录有滞后，中文与预印本要用其他源补。

## 七、故障排查

| 症状 | 处置 |
|---|---|
| `Web of Science starter API key is required` | 未配置 key：检查 `~/.dsh/.keys/wos-apikey.txt` 非空，再用 `get_platform_status` 确认 |
| `Invalid or missing API key`（401） | key 错误，或 Clarivate 侧订阅未批下来 |
| `Error executing tool` + 日志 429 / quota | 超额：等配额重置或降低检索频率 |
| `Web of Science Expanded API is not configured` | 需独立 Expanded key，本机没有——改用 OpenAlex 或网页版 |
| 结果为空 | 检索式过窄或标签用错：先放宽到单一 `TS=`，再用 `AND` 收窄 |
| 没有 `mcp__wos__*` 工具 | MCP 没挂上：确认 `cordis.patch.yml` 有 `mcp-wos` 条目且 DSH 重启过 |
| 想核对整条链路 | `get_platform_status` 返回 baseUrl、能力与 key 状态 |

## 八、与其他技能衔接

1. **定经典 → 开放源补广度**：WoS 出 10-20 条核心文献后，用 `<SKILLS_DIR>\lit-review\scripts\lit_search.py "<检索式>" -n 30` 取 OpenAlex/Crossref/S2 结果按 DOI 去重。
2. **引用格式化**：DOI 交给 `lit_search.py --doi <DOI> -f bibtex` 输出 BibTeX/RIS。
3. **拿全文**：按 `paper-search` 三级策略（开放直链 → 机构库 → 浏览器 CDP）。
4. **成稿**：按 `lit-review` 流程写综述，WoS 提供"被引/收录"判据。

## 九、维护须知

改 `SKILL.md` **热更新**；改 `scripts/`、`references/`、MCP server 配置需重启 DSH 才生效。
