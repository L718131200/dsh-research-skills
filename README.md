# dsh-research-skills · 科研工作流

> 面向 DeepSeek Harness（DSH）的**文献调研与课题管理技能包**。
> 把「一个模糊课题」变成「一份可交付的文献产出」：
> **检索 → 去重 → 富化 → PRISMA 筛选 → 挑重点 → 取全文 → 引用格式化与真伪校验**。
>
> 纯 Python / Node 实现，无框架依赖；**核心检索链路只用公开 API，不需要任何商业数据库凭据**。

**English** — A skill pack for AI agents (DSH) that runs an end-to-end academic literature
workflow: multi-source search, de-duplication, OpenAlex enrichment, PRISMA-based screening,
ranked reading lists, legal full-text retrieval, and citation formatting / verification.
Pure Python + Node, no framework dependency, public APIs only for the core path.

---

## 课题工作台

`research-workbench` 适合需要跨会话推进的课题，可把来源、证据、方案、样品、分析运行和报告版本记录在同一项目目录。只做检索、精读或引用整理时，继续使用 `research`。课题工作台可以按需复用本包的文献工具，也可以使用当前会话已有的来源和分析工具。

将整个 [`research-workbench`](skills/research-workbench/) 目录（含 `references/`）复制到 DSH 扫描的技能目录。只给当前项目安装时，放在项目根目录的 `.dsh/skills/`，按下方安装方式可以全局使用。

在课题会话里运行：

```text
/research-workbench 整理这个课题已有的 PDF 和实验记录，核对结论依据，列出当前缺口与下一步。
```

课题资产写入项目文件，由 DSH 会话按需读写。可用的数据源、全文解析、统计和排版能力取决于当前 DSH 环境。

---

## 它解决什么问题

用 LLM 做文献调研，常见的翻车不是"搜不到"，而是**静默地把错误结果当成对的**：

| 陷阱 | 后果 |
|---|---|
| 把 `AND` / `OR` 写进检索式 | OpenAlex 不报错，但把操作符**当普通词**，命中数虚增、结果被稀释 |
| 用 `adsorb*` 之类通配 | OpenAlex 直接 HTTP 400 |
| 单源失败 / 名字写错 | 脚本**退出码仍是 0**，返回 0 条看着像"这个主题没文献" |
| 主题口径不匹配 | 静默滤掉 98% 的记录，只输出几篇，却没有任何提示 |
| 撤稿标记字段名写错 | 撤稿过滤空转，引用到已撤稿文献 |
| 只看退出码 | `selftest` 通过 ≠ 结果正确 |

本技能包把这些**逐个变成显式报错或告警**，并在 `selftest.py` 里用 12 项语义断言兜底。

## 核心特性

- **三源并行检索**：OpenAlex（主力，唯一带摘要）/ Crossref / Semantic Scholar（可选 key），
  线程池并发，单源失败不影响其他源，各源状态实时打进 stderr。
- **真正的去重**：DOI 归一化（会剥掉 ACS 补充材料 `.s001`、RSC 同行评审 `/v1/review3` 后缀），
  无 DOI 时退回"标题 + 年份"，重复时**合并**为信息更全的一条。
- **PRISMA 可审计数字链**：`①读入 → ②主题过滤 → ③剔除撤稿 → ④叠加过滤 → ⑤最终精选`，
  全程写在 stderr；**"partial ≠ 查全"** 是本包的硬纪律。
- **领域知识外置为画像**：主题口径 / 分桶 / 期刊权重都在 `profiles/*.toml`，
  **换课题只改画像、不改代码**。
- **批量 DOI / arXiv ID 解析**：arXiv ID 自动转 `10.48550/arXiv.<id>`，
  解析走**三层回退 Crossref → OpenAlex → arXiv API**（arXiv 的 DataCite DOI 并非都被 OpenAlex 收录）。
- **引用**：RIS / BibTeX / APA / IEEE / Markdown 多格式互转（不重复联网），
  并可配合 `reference_checker` 工具做**引用真伪校验**。
- **合规取全文**：优先开放获取（OpenAlex locations / Unpaywall / arXiv / Europe PMC），
  其次是**你自己所属机构已订阅**的渠道；**拿不到就如实报告**，不用盗版渠道、不用别的论文充数。

## 安装

本包是 **DSH 技能**，目录约定为 `<技能根>/<技能名>/SKILL.md`（见 DSH 文档）。

```bash
git clone https://github.com/L718131200/dsh-research-skills.git
cd dsh-research-skills

# 1) 把 skills/ 下的目录复制进你的 DSH 技能根目录
#    典型位置：<DSH_HOME>/skills/   （DSH_HOME 默认 ~/.dsh）
cp -r skills/*  ~/.dsh/skills/

# 2) 依赖：只需 Python 3.9+ 与 Node 18+（核心链路零第三方包）
python -c "import sys; print(sys.version)"
node -v
```

**可选**：Semantic Scholar API key（无 key 时该源会恒返 429，包内会自动跳过它而不报错）

```bash
# 任选其一
export SEMANTIC_SCHOLAR_API_KEY=xxx
export S2_KEY_FILE=/path/to/s2-api-key.txt
# 或放到约定位置：~/.dsh/.keys/s2-api-key.txt
```

## 快速开始

设 `<SKILLS_DIR>` 为你的技能根目录（例如 `~/.dsh/skills`）：

```bash
S=<SKILLS_DIR>/lit-review/scripts

# 1) 检索（多源并行 + 去重）
python "$S/lit_search.py" "CO2 hydrogenation to methanol catalyst" -n 200 -f json --out raw.json

#    多组关键词建议一次跑完再合并（覆盖度更高）
python "$S/lit_batch.py" queries.txt --sources openalex,crossref -n 200 -f json --out batch.json

# 2) 富化（补 OpenAlex 指标 + 撤稿标记）
python "$S/enrich_papers.py" raw.json --out enriched.json

# 3) 筛选（PRISMA 数字链 + 挑重点 + 生成卡片）
python "$S/rank_papers.py" enriched.json --topic any --top 30 --out-md picks.md --cards-dir cards

# 4) 引用格式化
python "$S/refs_from_json.py" enriched.json -f ris --out refs.ris

# 5) 自检（12 项语义断言）
python "$S/selftest.py" --json raw.json --enriched enriched.json
```

> `--topic` **必须显式给**：不传时默认取画像里第一个口径，与本库不匹配时会静默滤掉绝大部分记录
> （包内已加低保留率告警，但显式给才是正解；不确定就用 `--topic any`）。

## 技能构成

| 技能 | 作用 |
|---|---|
| **`research`** | **入口技能**：五步流水线 + 高频操作 + 铁律 + 指针（建议优先加载这一个） |
| [`research-workbench`](skills/research-workbench/SKILL.md) | 跨会话推进科研课题，关联证据、方案、实验、分析与报告 |
| `lit-review` | 检索与筛选的**方法论全文** + 7 个核心脚本 + 画像 |
| `paper-search` | 全文获取：元数据 → OA 直链 → 机构订阅，经真实浏览器（CDP）取付费全文 |
| `web-research` | 通用网页抓取：穿透 Cloudflare、复用登录态、多引擎检索、截图取证 |
| `wos-research` | Web of Science 专线用法（**需要你自备 WoS API 或相应 MCP**） |

> 集成方式见 `research/SKILL.md`：它把另外几个作为"深挖资料"用绝对路径指针引用，
> 因此复制到你的技能目录后，**记得把文档里的 `<SKILLS_DIR>` 换成你的实际路径**。

## 设计要点

- **默认按原始被引排序**。Thelwall 2025（97,816 篇）的实证表明它至少不劣于各类领域归一化指标，
  所以本包**不自造加权公式**（`--sort score` 是可选启发式，且已在文档里标注"无文献计量学依据"）。
- **静默失败优先于功能**。每个"看起来能跑但结果错"的路径都被显式化：
  源名写错 → `exit 2` 并列出可用源；口径名不存在 → `exit 2`；未识别的输入行 → 计数告警。
- **只在 Windows 上有额外约束**。包内脚本以 Windows（PowerShell 5.1 / 无 bash）为第一现场，
  但核心脚本本身跨平台；`.cmd` 启动脚本仅 Windows 需要。

## 合规与边界

- **不使用任何代理 / VPN 通道**去"绕过"授权；机构资源只在**你自己所属机构已订阅**的范围内取用。
- **不使用 Sci-Hub、LibGen 等盗版渠道**。
- **不批量下载**，尊重出版商条款。
- 拿不到全文时，正确交付是：`在线免费可读(给链接)` / `经证据确认无 OA 版本(给 DOI + 免费的综述或预印本)`，
  **绝不能写"这篇不开放"** —— 那是把抓取失败伪装成客观限制。
- 本包**不包含任何凭据**；所有 key 都通过环境变量或 `~/.dsh/.keys/` 读取。

## 目录结构

```
dsh-research-skills/
├── skills/
│   ├── research/SKILL.md              # 入口（建议先读这个）
│   ├── lit-review/
│   │   ├── SKILL.md                   # 方法论全文
│   │   ├── CHANGELOG.md
│   │   └── scripts/*.py               # 7 个核心脚本
│   ├── paper-search/
│   │   ├── SKILL.md
│   │   ├── references/*.md            # 实测记录与 SOP
│   │   └── scripts/*                  # CDP 取全文等
│   ├── web-research/{SKILL.md,scripts/}
│   └── wos-research/SKILL.md
└── LICENSE
```

## 已知限制

- **不是"查全"工具**：OpenAlex/Crossref 不执行布尔逻辑，结果是"抽样重点库"。
  真布尔检索请用数据库网页端，或直接调 OpenAlex 的 `filter=title_and_abstract.search:`。
- **中文文献库（如知网）通常需要人工过一次验证**，无人值守下"中文已查全"不成立。
- Google Scholar 在部分网络环境不可用。
- 付费全文依赖**你的机构订阅**；不同机构覆盖范围差异很大。
- 自动化测试覆盖的是"结构性故障"，**语义正确性仍需人工抽查**。

## License

MIT，见 [LICENSE](LICENSE)。
