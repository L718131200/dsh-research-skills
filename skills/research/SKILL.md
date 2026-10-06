---
name: research
description: 科研文献工作流总入口——检索、去重、富化、PRISMA 筛选、挑重点、全文获取、引用格式化与引用真伪校验的完整链路。当任务涉及文献调研、综述、系统综述/PRISMA、related work、研究现状、查全率、从海量结果里挑重点/选必读/给几篇经典、高被引经典文献、idea 可行性评估、选方向、参考文献整理与校验、BibTeX/RIS/Zotero 导出、引文追踪（滚雪球）、文献计量与共被引、DOI 与被引查询、Web of Science 检索与 SCI/SSCI/ESCI 收录判定、机构发文统计、下载或精读 PDF 全文、MinerU/read_pdf 结构化解析、付费墙与机构订阅判定、拿不到全文时怎么交付时使用。本技能统一了原先分散的 lit-review / paper-search / wos-research 三个入口。
---

# 科研文献工作流

**一句话**：从「一个模糊课题」到「一份可交付的文献产出」的完整链路——检索 → 去重 → 富化 → PRISMA 筛选 → 挑重点 → 取全文 → 引用格式化与真伪校验。

> **本技能是科研文献工作的唯一入口。** 原先的 `lit-review` / `paper-search` / `wos-research` 已降级为**脚本宿主与深挖资料**（仍可用 `/lit-review` 等手动调用，但模型侧不再单独命中）。需要细节时按 §9 的指针读它们的原文。

## 0. 三个前置事实（先读，否则必踩）

1. **环境**：Windows + **PowerShell 5.1**（禁用 `??`/`?.`/三元/`-Parallel`）、**无 bash**（Git Bash 在 `C:\Program Files\Git\bin\bash.exe`）、Python 3.11、Node 24。网络**一律直连，禁用任何代理/VPN 通道**。
2. **重型服务不自启**，用前必须手动起、用后必须关（16 GB 内存机，勿常驻）：
   - Edge 调试实例 `:9222` → `<SKILLS_DIR>\paper-search\scripts\start-edge.cmd`
   - MinerU 栈 `:18000/:18002` → `<SKILLS_DIR>\paper-search\scripts\start-mineru-stack.cmd`
   - 启动**必须** `Start-Process cmd -ArgumentList '/c','<脚本>'` 包一层；裸 `Start-Process -FilePath x.cmd` 会**静默不启动**且挂住调用方。
3. **最大的风险不是"跑不动"，而是"退出码 0 但结果错"。** 本文所有 ⚠️ 都是实测踩过的静默失败，不是理论风险。

## 1. 五步流水线

记 `$S = <SKILLS_DIR>\lit-review\scripts`（本文所有脚本都在这里）。

| 步 | 动作 | 命令 | 产物 |
|---|---|---|---|
| 1 | **检索**（多源并行 + 去重） | `python "$S\lit_search.py" "关键词" -n 200 -f json --out raw.json` | `raw.json` |
| 2 | **富化**（补 OpenAlex 指标 + 撤稿标记） | `python "$S\enrich_papers.py" raw.json --out enriched.json` | `enriched.json` |
| 3 | **筛选**（PRISMA 数字链 + 挑重点 + 卡片） | `python "$S\rank_papers.py" enriched.json --topic <口径> --top 30 --out-md 精选.md --cards-dir cards` | `精选.md` + 卡片 |
| 4 | **取全文**（四级降级链） | 见 §5 | PDF + 文本 |
| 5 | **引用**（格式化 + 真伪校验） | `python "$S\refs_from_json.py" enriched.json -f ris --out refs.ris` + `reference_checker` 工具 | RIS/BibTeX/APA |

**多组关键词要一次跑完再合并**：`lit_batch.py queries.txt -n 200 -f json --out batch.json`，
然后用 `merge_libs.py` 做并集去重。单次查询有上限，靠多组关键词提高覆盖。

**自检**：`python "$S\selftest.py" --json raw.json --enriched enriched.json`
—— ⚠️ **退出码 0 不代表结果对**（它只覆盖结构性故障）；12 项断言里最值得盯的是"字段名一致性"和"撤稿正向断言"。

## 2. 检索（第 1 步）要点

- **`-n` 是「每个源」的上限，不是总量**：实测 `-n 15`→34 条、`-n 60`→125 条、`-n 200`→337 条；OpenAlex 单源封顶 200、S2 封顶 100。
- **默认源** = `openalex,crossref`；**检测到 S2 key 就自动加 s2**（环境变量 `SEMANTIC_SCHOLAR_API_KEY`/`S2_API_KEY` 优先，其次 `~/.dsh/.keys/s2-api-key.txt`、`~/.dsh/.keys/s2-api-key.txt`）。无 key 时匿名调 S2 基本恒 429。
- ⚠️ **`--sources` 写错源名会 exit 2**（2026-10-06 起加了入口校验，原先静默丢弃、全错时返回 0 条却仍 exit 0）。可用源只有 `openalex,crossref,s2`。
- ⚠️ **`*` 通配会让 OpenAlex 直接 HTTP 400**（唯一会 400 的写法）。`AND`/`OR`/`NOT` 不报错但**被当普通词**（`MOF AND water` 与 `MOF water` 命中数完全相同；`NOT` 反而放大集合）。
- ✅ **引号精确短语是有效的**（OpenAlex 261,959 → 4,412；S2 也认）。**要固定短语就加双引号**，别浪费这个能力。
- **三源对同一串解释完全不同**：只有 S2 真执行布尔；Crossref 一律不认（total 恒百万级、**无区分度**，不能拿它判断"查全"）。
- **要真布尔检索** → 用 WoS / ScienceDirect 网页端，或直接调 OpenAlex `filter=title_and_abstract.search:`。
- ⚠️ **PowerShell 5.1 传带引号的检索式**须写 `'\"metal-organic framework\" \"water stability\"'`（单引号包整串 + `\"` 转义）；直接写 `"a b" "c d"` 会被拆成多个参数 → argparse 报 `unrecognized arguments`、**exit 2**。
- **批量模式**：`file://refs.txt` 每行一个 **DOI 或 arXiv ID**；arXiv ID 会自动转 `10.48550/arXiv.<id>`，解析走**三层回退 Crossref → OpenAlex → arXiv API**（arXiv 的 DataCite DOI 并非都被 OpenAlex 收录）。未识别的行会**计数警告**，不再静默丢弃。

## 3. 筛选（第 3 步）要点

- ⚠️ **必须显式给 `--topic`**。不传时默认取画像里**第一个**口径，与本库不匹配时会静默滤掉绝大部分（实测 `①125 → ②2`）。现在保留率 < 20% 会打 `[warn]`，但**显式给口径才是正解**；不确定就用 `--topic any`。
- 口径名**必须存在于画像的 `[patterns]`**，否则 exit 2（原先静默恒 0 条）。
- **PRISMA 数字链写在 stderr**（`①读入 → ②主题过滤 → ③剔除撤稿 → ④叠加过滤 → ⑤最终精选`）——交付时必须同时报告这条链，**"partial ≠ 查全"**。
- 常用参数：`--top` / `--per-tag` / `--tag` / `--min-citations` / `--min-year` / `--require-abstract` / `--max-per-author` / `--sort {cited,score,fwci,velocity}` / `--weights`（仅 `--sort score` 有意义）/ `--year`（**旧年份课题必须显式给**，否则年均被引按今年算）/ `--clean-cards`（把过期卡片**移入** `_stale-<时间戳>/`，不删除）/ `--out-csv`。
- **排序默认按原始被引**——Thelwall 2025（97,816 篇）证实它至少不劣于各类领域归一化指标，**别自造加权公式**。
- 领域知识全在画像 `profiles/*.toml`（`[patterns]`/`[topic.*]`/`[[buckets]]`/`[[venue]]`/`[meta]`），**换课题只改画像、不改代码**。
  ⚠️ `[paths]` 段目前**只是记录性元数据，脚本不读取**；产物落点一律由 `--out`/`--out-md`/`--cards-dir` 决定。

## 4. 引用（第 5 步）要点

- `refs_from_json.py`：**默认格式 `ris`**，另支持 `bibtex/markdown/apa/ieee/json`；`--min-citations`/`--min-year`/`--max-year`/`--sort`/`--skip`/`--top`。
- **导出 Zotero 两个坑**（实测）：URL 必须带唯一 `?session=`（Zotero 自身 null bug）、**RIS 不能含 `N1`**（会变成垃圾子笔记）。
- ✅ **引用真伪校验**：装好的 `reference_checker` 工具可直接对 `.pdf/.bib/.tex/.txt` 或粘贴文本逐条查 Crossref/OpenAlex/arXiv，报 `found / partial / not_found`，并按输入风格给出修正后的引用。
  ⚠️ 它的 `not_found` 意思是"这些索引里没有接近的记录"，**不等于"这篇是假的"**（中文期刊、老文献常被漏检）——措辞要如实。

## 5. 全文获取（第 4 步）：按序降级，别跳步

```
① 查证  mcp__wos__get_paper_by_doi(platform="all")   # 一次聚合 WoS+PubMed+S2+Crossref
② 查 OA OpenAlex works/doi:<DOI> 的 locations[] 全量 + Unpaywall best_oa_location
③ 取 OA arXiv 直链 / Europe PMC `?pdf=render` / bioRxiv·medRxiv
④ 取订阅全文 start-edge → fetch-page --wait 30000 过 CF → getpdf 打出版商直链
⑤ 校验  %PDF 头 + 体积下限 + pypdf 页数 + 首页标题
⑥ 分类交付 已下载 / 在线免费可读(给链接) / 经证据确认无 OA 版本(给 DOI+综述)
```

- ⚠️ **先批量查清可获取性再下载**（实测：批量判定的做法 15 分钟收工；边查边下、反复探测、还并行委派同一批文献会把时间翻倍）。
- ⚠️ **`fetch-page.mjs` 没有 `--out`**：传了会被**静默忽略**（exit 0 但文件不生成）。落盘只能用 `> out.json`。只有漏掉 URL 才 exit 2。
- ⚠️ **付费全文必须由浏览器发起**：CDP `Fetch.enable({requestStage:'Response'})` 在网络层拦二进制；`Network.getResponseBody` 会被 Edge PDF 查看器骗成 348 B 占位 HTML，裸请求签名直链被 CloudFront 拒。
- ⚠️ 收尾用 `node …\paper-search\scripts\stop-edge.mjs`；`Stop-Process -Force` / `taskkill /F /PID` 对调试实例是**假清理**（报 Access is denied），`taskkill /F /IM msedge.exe` 会**杀掉用户自己的浏览器**。
- **精读**：`read_pdf` 走 MinerU，**必须先起栈**（18000/18002 未监听时直接调用必失败）；`focus` 参数**只能传单值字符串**（`focus:"text"`），传数组会报 `must match exactly one oneOf branch`。看图一律 `render.py` + `read_image`（`vision_*` 外部服务会长时间超时）。
- **拿不到时如实说**：写"经证据确认无 OA 版本"，**绝不能写"这篇不开放"**（那是把抓取失败伪装成客观限制）。合法途径＝机构订阅 / 图书馆文献传递（所在高校图书馆）。

## 6. Web of Science（需要权威被引与收录判定时）

用 `mcp__wos__*`（23 个工具）。**字段名真相**（实测，照旧文档写会找不到数据）：

- 被引数是**顶层 `citation_count`**；**不存在** `timesCited`、`citations[]`、`metadata`。
- 入藏号是 `paper_id`；`extra` 是 **JSON 字符串**，内含 `wosLinks.{record,citingArticles,references,related}` 与 `abstractAvailable`。
- **Starter 的 `abstract` 恒为空字符串**——那是能力边界，不是"这篇没摘要"；要摘要走 OpenAlex/S2。
- 总量只在返回文本首行 `Found N Web of Science papers.` 里。
- `get_citations` 只有 `doi`/`forceRefresh`；`get_paper_by_doi` 要显式 `platform="all"` 才聚合多源。
- 本机 WoS **Expanded 未配置**（`missing`）→ 引文/参考文献明细拿不到，改走 OpenAlex 或网页版。
- 检索式语法（TS/TI/AU/SO/DT/OG/PY、SCI/SSCI 收录判定）细节见 §9 指针。

## 7. 会静默失败的地方（动手前扫一眼）

| 写法 | 后果 |
|---|---|
| `Start-Process -FilePath x.cmd` | 浏览器/服务**不启动、零报错**；必须 `cmd /c` 包装 |
| `fetch-page.mjs … --out x.json` | exit 0 但**文件不生成**；必须 `> x.json` |
| 不传 `--topic` 跑 `rank_papers.py` | 口径不匹配时静默滤掉 98%，只出几篇 |
| `--sources` 写错源名 | 现在会 exit 2（已修）；旧版静默返回 0 条 |
| 富化数据里 `is_retracted` 被改名 | 撤稿过滤静默空转；`selftest` 现在会报"缺字段" |
| `Stop-Process -Force` 关调试浏览器 | 报 Access is denied，浏览器其实还活着 |
| 只看 `lit_search` 的退出码 | 单源失败时仍 exit 0；必须看 stderr 的源状态 |

## 8. 能力边界（做不到什么，别硬凑）

- **中文库（知网）必须人工过一次滑块验证**；无人值守下"中文文献已查全"不成立。
- **Google Scholar 本机不可用**（连接超时）。
- **Elsevier/Springer/Wiley/Scopus 的 API key 均未配置** → 只能走网页链路，无法大规模元数据拉取。
- **机构订阅覆盖面有限**：Nature 子刊、IOPscience、APS/PRL 等有拿不到的情况；最终以**出版商页面原话**为准（Primo/君武的「在线全文」绿标**不可靠**）。
- `read_pdf` 的 `view:page` 需要 Poppler（本机无）。
- 未实现：共被引聚类、突发检测、主路径分析、主动学习筛选（ASReview）。

## 9. 深挖指针（需要细节时用 `read` 工具读这些绝对路径）

| 需要什么 | 读哪里 |
|---|---|
| 调研方法论全文（PICO、PRISMA 十项断言、画像字段、换课题三步） | `<SKILLS_DIR>\lit-review\SKILL.md` |
| 全文获取全链路与各出版商通堵矩阵、批量取原文 SOP | `<SKILLS_DIR>\paper-search\SKILL.md` |
| 批量取原文 11 条 SOP、缺口文献穷尽判定 | `<SKILLS_DIR>\paper-search\references\fulltext-chain-audit-2026-10-06.md` |
| 全局环境冲突与 MinerU 桥接协议 | `<SKILLS_DIR>\paper-search\references\env-conflict-2026-10-04.md`、`mineru-bridge-protocol.md` |
| WoS 高级检索式语法与收录判定 | `<SKILLS_DIR>\wos-research\SKILL.md` |
| 通用网页抓取（穿透 Cloudflare、登录态、多引擎、截图） | `<SKILLS_DIR>\web-research\SKILL.md` |
| 实测审计证据（14 条脚本缺陷 + 修复记录） | `<AUDIT_DIR>/lit-verify\report.md` |

> **本技能的定位**：它是**路由与高频操作入口**；单点细节一律以上表中原文为准。
> 技能目录的版本控制：`<SKILLS_DIR>` 已是 git 仓库，改动前先 `git status`，回滚用 `git checkout`。
