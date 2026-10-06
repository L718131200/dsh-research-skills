# 学术全文获取：全链路与工具实测（2026-10-06，本机）

> 场景：批量获取某个主题的论文原文（以 2026 年诺贝尔物理学奖 / 生理学或医学奖为例）。
> 结论先行：**链路 = MCP 查证与取 OA → 技能脚本 + 有头浏览器取订阅全文 → 校验归档**。
> 校园订阅覆盖不到的文献，任何合法通道都拿不到；交付时必须写"经证据确认无 OA 版本"，
> **绝不能写"这篇不开放"**（那是把抓取失败伪装成客观限制）。

---

## 1. MCP 平台状态（`mcp__wos__get_platform_status` 实测，16 个源）

| 平台 | search | download | citations | key 状态 | 备注 |
|---|---|---|---|---|---|
| arXiv | ✅ | ✅ | — | 不需要 | 物理/天文/CS/数学的主力 |
| Web of Science **Starter** | ✅ | — | ✅ | **已配置** | 真实被引数；配额 5000/天（实测仅用 2） |
| Web of Science **Expanded** | — | — | — | **missing** | 引用追踪类工具（`get_webofscience_related_records`）依赖它 → 不可用 |
| PubMed | ✅ | — | — | 不需要 | |
| bioRxiv / medRxiv | ✅ | ✅ | — | 不需要 | |
| Semantic Scholar | ✅ | ✅(下载实测失败) | ✅ | 不需要 | 限速约 1 req/s，常 429 |
| IACR ePrint | ✅ | ✅ | — | 不需要 | 密码学 |
| Google Scholar | ✅(实测超时) | — | ✅ | 不需要 | 抓取不稳 |
| Crossref | ✅ | — | ✅ | 不需要 | 补题名→DOI |
| **ScienceDirect** | ✅ | — | ✅ | **missing** | 需 Elsevier key |
| **Springer** | ✅ | ✅ | ✅ | **missing** | 有 key 才能下载 |
| **Wiley** | — | ✅ | — | **missing** | 需 TDM key |
| **Scopus** | ✅ | — | ✅ | **missing** | 需 Elsevier key |
| Sci-Hub | 禁用（`enabled=false`） | — | — | 不需要 | **合规红线，不启用** |
| ScrapingAnt | 禁用 | — | — | — | 第三方抓取服务，未启用 |

**要点**：缺 key 的平台（Elsevier/Springer/Wiley/Scopus）影响的是**程序化检索/下载入口**；
它与"学校是否订阅该库全文"是**两条独立通道**——订了刊不等于有 TDM key，反之亦然。

## 2. MCP 工具逐个实测

| 工具 | 实测结果 | 用法要点 |
|---|---|---|
| `get_paper_by_doi(platform="all")` | ✅ **最有价值** | 一次聚合 WoS + PubMed + Semantic Scholar + Crossref：被引数、卷页、PMID、**参考文献 DOI 全表** |
| `get_citations(doi)` | ✅ | S2 的被引/参考文献/影响力被引 |
| `search_papers(platform=...)` | ✅ | 多源检索 |
| `search_webofscience` | ✅ | WoS Starter，真实被引数 |
| `search_arxiv` | ✅（**author 过滤不可靠**，按作者搜会返回无关论文） | 用关键词 |
| `search_crossref` / `search_pubmed` | ✅ | |
| `download_paper(platform="arxiv")` | ✅ | 按 arXiv ID 直下 PDF；`savePath` 只接受其 downloads 根目录内的**相对路径** |
| `download_paper(platform="semantic")` | ❌ 422 | 该篇 S2 无 PDF |
| `download_public_paper(platform="publisher")` | ❌ `restricted_target` | 对 Nature 等出版商**策略性不抓** |
| `download_public_paper(platform="googlescholar")` | ❌ | 要求先由 `search_google_scholar` 产生的不透明 session 引用 |
| `discover_paper_access(doi)` | ❌ `restricted_target` | 同上，出版商目标被限 |
| `get_paper_markdown` | ❌ `provider_unavailable` | 出版商 markdown 通道未配置 |
| `get_webofscience_related_records` | ❌ | 需要未配置的 **Expanded** key |
| `search_springer` / `search_scopus` / `search_sciencedirect` | ❌ | 缺 API key（`SPRINGER_API_KEY` 等） |
| `search_google_scholar` / `search_semantic_scholar` | ❌ 超时 / 限流 | 不稳定，别作为主路径 |

## 3. 技能脚本链（paper-search / web-research）

| 脚本 | 作用 | 实测要点 |
|---|---|---|
| `meta.mjs --doi` | OpenAlex + Crossref + S2 元数据 | 秒级；S2 常 429 |
| `probe-article.mjs <文章页>` | 从文章页取 PDF 直链 | **`pdfLinks=0` 就是"无权限"的信号**（Nature 子刊即如此） |
| `start-edge.cmd` | 起有头调试浏览器（CDP 9222） | 必须 `Start-Process cmd /c` 包装；勿常驻 |
| `fetch-page.mjs <url> --wait 30000` | 打开页面并等待 | **过 Cloudflare "请稍候…" 的唯一有效方式**（title 变真实标题即通过） |
| `getpdf.mjs <pdf直链> <out>` | CDP `Fetch` 域在网络层截 PDF 二进制 | **必须由浏览器发起**；纯 HTTP 会拿到挑战页/占位 HTML |
| `shot.mjs <url> <out.png>` | 截图 | 供多模态查看验证页；配合 `read_image` |
| `render.py <pdf> --pages` | 渲染 PDF 页为 PNG | 文本层乱码时看图 |
| `stop-edge.mjs` | 关闭调试浏览器 | **禁用 `taskkill /F /IM msedge.exe`** |

## 4. 浏览器通道：各出版商实测矩阵（校园网直连）

| 站点 | 结果 | 正确姿势 |
|---|---|---|
| arXiv | ✅ | `https://arxiv.org/pdf/<id>`，无鉴权 |
| Europe PMC | ✅ 6/6 | `https://europepmc.org/articles/<PMCID>?pdf=render`，**由浏览器发起** |
| PMC 的 `/pdf/` 子路径 | ❌ | reCAPTCHA；改用上面的 Europe PMC 通道 |
| Science（science.org） | ✅ | 先 `fetch-page --wait` 过 CF，再 `getpdf` 打 `.../doi/pdf/<DOI>?download=true` |
| Royal Society | ✅ | 同上，用 `article-pdf/...` 直链 |
| **Nature 主刊** | ✅ | `https://link.springer.com/content/pdf/<DOI>` 直出 PDF |
| **Nature 子刊（Nat. Neurosci. / Nat. Methods）** | ❌ | 同通道返回 HTML；**对照组能出 PDF → 是订阅粒度问题** |
| ScienceDirect（Elsevier） | ✅ | 机构授权（页面显示 `Brought to you by: the author's institution`），经浏览器抓 `pdfft?...md5=...` 直链 |
| JINST / IOPscience | ✅（本任务中成功） | `https://iopscience.iop.org/article/<DOI>/pdf` |
| APS / PRL | ❌ | `journals.aps.org/prl/pdf/<DOI>` 未捕获 PDF，原因未定位 |

## 5. 降级链（确定用法，按序执行）

```
输入：DOI 清单（或主题 → 先用 MCP 检索定位 DOI）
 ① 查证：mcp__wos__get_paper_by_doi(platform="all")   # 一次拿全四源元数据+被引+参考文献
 ② 查 OA：OpenAlex works/doi:<DOI>（看 locations[] 全量）+ Unpaywall best_oa_location
 ③ 取 OA：download_paper(platform="arxiv") / arXiv 直链 / Europe PMC render
 ④ 取订阅全文：start-edge → fetch-page --wait 30000 过 CF → getpdf 打出版商直链
 ⑤ 校验：%PDF 头 + 体积下限 + pypdf 页数 + 首页标题 + content-type 含 pdf
 ⑥ 分类交付：已下载 / 在线免费可读(给链接) / 经证据确认无 OA 版本(给 DOI+免费综述)
```

## 6. 本机硬约束

1. **直连，不用任何代理/VPS**（系统代理保持关闭）；也不要把来路不明的本地端口当代理测试。
2. 启动浏览器必须 `Start-Process cmd -ArgumentList '/c','<start-edge.cmd>'` 包一层，直接 Start-Process 会静默失败。
3. 别用 `Get-ChildItem -Recurse` 看下载进度——浏览器 profile 目录会刷出几千行，烧光上下文。
4. 大文件（>10MB）下载放后台，避免前台超时被中断。
5. 不要对同一批文献既委派子代理又自己再跑一遍。
6. 临时 `probe*.json` 含签名令牌，用完即删；`taskkill /F /IM msedge.exe` 禁用。

## 7. 本案缺口 6 篇的穷尽式判定（2026-10-06）

Boyden 2005（Nat. Neurosci.）、Zhang 2006（Nat. Methods）、Aravanis 2007（J. Neural Eng.）、
AMANDA 2001（Nature）、Halzen 2017（Nature Physics）、Halzen 1999（The Sciences）——

全部渠道均**无合法可得副本**，证据链：

1. **Unpaywall**：6/6 `is_oa=false`、`oa_status=closed`、无 `best_oa_location`
2. **OpenAlex**：`locations[]` 无任何 pdf_url
3. **MCP**：`discover_paper_access` / `download_public_paper(publisher)` → `restricted_target`；
   `download_paper(semantic)` → 422
4. **arXiv**：无预印本（Aravanis 2007 检索无果）
5. **Springer Nature 直链对照实验**：同一时刻同一 UA 下 `nature05744` 直出 `%PDF`（1819699 B），
   而这四篇（nn1525 / nmeth936 / 35068509 / nphys3816）均返回 `text/html`
   → **差异是订阅权限，不是反爬**
6. **浏览器 + 校园网**：Nature 主刊可下、子刊无 PDF 入口

→ 结论：这 6 篇必须在**已登录的机构订阅环境**（校内 IP 或 CARSI/WAYF 认证）下按 DOI 自取，
或走图书馆文献传递。**不得用 Sci-Hub/LibGen 等渠道，也不得用其他论文充数。**

---

## 8. 学校（笔者所在高校）订阅资源实测（2026-10-06，含对第 7 节的修正）

### 8.1 入口与判定规则

- **君武学术搜索 = Primo 发现系统**：
  `<机构 Primo 检索入口>`
  （图书馆说明：<图书馆说明页> ）
- 学校自述的判定规则：结果显示 **「在线全文」= 可看**；显示 **「无全文」= 我校未购买该文章使用权**，
  仍可通过**文献传递**获取（<图书馆文献传递页> ）。
- 检索语法：`query=any,contains,<关键词或题名>`；**用完整英文题名往往命中率最高**，纯 DOI 检索经常返回 0 条。

### 8.2 ⚠️ Primo 的「在线全文」标记不可靠

Boyden 2005（`10.1038/nn1525`）在 Primo 中显示 **「下载全文 / 阅读全文 / 在线全文」**，
但打开 nature.com 原页面，出版商明确回：

```
Access to this article via Springer <Region> eJournal Consortium is not available.
This is a preview of subscription content, access via your institution
[Change institution] [Buy or subscribe]
```

→ **权限判定必须以出版商页面的实际提示为准，不能只信 Primo 的绿标。**

### 8.3 机构识别不是校园 IP 白名单

实测出口 IP 为 `221.7.131.184`（Nanning / AS4837 CHINA UNICOM，**非校园网段**），
但 nature.com 仍能识别出所属的 **Springer <Region> eJournal Consortium**（集团采购联盟）。

→ 认证走的是**联盟标识/会话**，与出口 IP 无关。**因此"挂校园 VPN"并不会改变某一篇是否在订阅范围内**；
反过来，只要能显示联盟标识，就说明机构通道本身是通的，问题只落在"这一篇在不在采购清单里"。

### 8.4 对照实验（同一时刻、同一通道、同一 UA）

| 论文 | `Download PDF` | `is not available` | `Buy or subscribe` | 联盟提示 |
|---|---|---|---|---|
| Boyden 2005（Nature Neuroscience **8**:1263） | 0 | **2** | 1 | 有 |
| Zhang 2006（Nature Methods **3**:785） | 0 | **2** | 1 | 有 |
| AMANDA 2001（Nature **410**:441） | 0 | **2** | 1 | 有 |
| Halzen 2017（Nature Physics **13**:232） | 0 | **2** | 1 | 有 |
| **对照：Zhang 2007（Nature **446**:633）** | 0 | **0** | 0 | 无 |

**读法**：对照组**完全没有付费墙提示**——所以"这篇能下"并不证明"有机构权限"，它本身是免费的；
反观四篇缺口，全部命中联盟的 `not available` + `Buy or subscribe`。
（我先前把"能下 nature05744"当作"有 Nature 主刊权限"，是**错误归因**。）

### 8.5 修正后的结论

- 学校**确有** Springer Nature 集团订阅（联盟名：**Springer <Region> eJournal Consortium**）；
- 但 **Boyden 2005 / Zhang 2006 / AMANDA 2001 / Halzen 2017 四篇不在该采购范围内**，
  这是出版商页面对当前会话的明确答复，不是"IP 不对"或"反爬"；
- IOP 的 Aravanis 2007 在 Primo 中**无记录**，同样不在范围内；
- 第 7 节里"Nature 子刊未订阅""需校内 IP 或 CARSI 登录"的推测**不准确**，以本节为准。
- **合法获取途径**：图书馆**文献传递**，或页面上的 `Buy or subscribe`（自费）；不得使用盗版渠道。

