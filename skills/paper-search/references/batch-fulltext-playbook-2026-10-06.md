# 批量取某个主题的"原文"：完整 SOP 与证据链（2026-10-06 诺奖取原文实战）

> 本文是 `paper-search/SKILL.md`「批量取某个主题的原文：固定顺序」的外移正文。**需要时读**——SKILL.md 只保留结论与固定顺序。
> 配套：`fulltext-chain-audit-2026-10-06.md`（逐工具实测矩阵、六步降级链）。

## 0. 一句话教训

为两个奖项抓几十篇原文时，**先批量查清可获取性再下载**能在 15 分钟内收工；
边查边下、反复探测、还并行委派同一批文献，会把时间与开销翻倍（本次第一轮就是这么浪费掉的）。

## 1. 优先用本机已接入的 WoS MCP（别手写脚本重复造轮子）

2026-10-06 实测能力矩阵，结论是 **MCP 管"查清事实 + 拿 OA 全文"，付费墙仍归本技能的脚本 + 有头浏览器**。

✅ 可用：

- `get_paper_by_doi(platform="all")` —— **一次调用聚合 WoS + PubMed + Semantic Scholar + Crossref**，
  给出被引数、期刊卷页、PMID，以及**整篇参考文献的 DOI 全表**；这一条就能替代手写的 DOI 核对脚本
  （本次就是靠它一眼看出 5 处 DOI 错配）。
- `get_citations`（被引 / 参考文献 / 影响力被引）、`search_papers`、`search_webofscience`（WoS 真实被引）。
- `download_paper(platform="arxiv"/"semantic"/…)` —— 按 arXiv ID 直下 PDF；
  注意 `savePath` **只接受其自身 downloads 根目录内的相对路径**，写绝对路径会报
  `escapes the download directory`。

❌ 不可用（别浪费轮次）：

- `download_public_paper(platform="publisher")` 与 `discover_paper_access`：对 Nature 等出版商直接返回 `restricted_target`。
- `get_paper_markdown`：报 `provider_unavailable`。
- `search_springer` / `search_scopus` / `search_sciencedirect`：需要未配置的 API key（`SPRINGER_API_KEY` 等）。
- Sci-Hub 相关适配器默认禁用，**也不要启用**。

## 2. 先拿权威清单，再动手

从官方页面、综述、发行方新闻稿里取被点名的 Key publications 与参考文献表，**不要凭印象列文献**
（本次清单里 5 处 DOI 是错的，都是靠第 3 步查出来的）。

## 3. 一条脚本批量查状态，先分类再下载

- `https://api.openalex.org/works/doi:<DOI>` → 看 `open_access` 与 **`locations`（全量数组，
  机构仓库版本只出现在这里，只看顶层字段会漏）**；
- `https://api.unpaywall.org/v2/<DOI>?email=<邮箱>` → `best_oa_location.url_for_pdf`；
- `oa_status=closed` 且无 locations 的，直接归入"无合法 OA"，不必再试。

## 4. 公开渠道优先

arXiv（`https://arxiv.org/pdf/<id>`，无鉴权）＞ PMC 免费版
（`https://europepmc.org/articles/<PMCID>?pdf=render`，**必须由浏览器发起，纯 HTTP 一律 403**）
＞ 出版商 OA。

## 5. 只剩付费论文时才动浏览器

- science.org 与 royalsocietypublishing.org 首访是 Cloudflare "请稍候…" 挑战页，纯请求必然失败；
  做法是 `fetch-page.mjs <文章页> --wait 30000` 等 title 变成真实标题，再从页面里取
  `.../doi/pdf/<DOI>` 或 `article-pdf/...` 直链交给 `getpdf.mjs`。
- **可下**：Science(science.org)、Royal Society、Nature 主刊、ScienceDirect、arXiv。
- **无入口，别反复试**：Nature 子刊（Nat. Neurosci. / Nat. Methods）、IOPscience（机器人验证）。

## 6. "程序抓不到" ≠ "这篇不开放"

403 只说明自动化被拦（PMC 就是程序 403、人点正常）。交付时务必区分
「经 OpenAlex/Unpaywall 证实无 OA 版本」与「本机未获取」，
**不把抓取失败伪装成客观限制，也不用别的论文充数**。

## 7. 不要用 `Get-ChildItem -Recurse` 查下载进度

目录里若有机型 profile（Edge user-data-dir）会一次刷出几千行、烧光上下文。只看目标目录顶层文件。

## 8. 不要对同一批文献既委派子代理又自己再跑一遍

并行只用于互不重叠的两批任务。

## 9. 绝不使用代理 / VPS 通道

系统代理保持关闭，浏览器与脚本一律**直连**。不要启用任何翻墙代理去"绕过"授权 ——
那既解决不了"某篇是否在订阅范围内"的问题（机构识别靠的是联盟会话，与出口 IP 无关，见 §10），
也会让访问路径失去可审计性。

> ⚠️ 另注意：本机某些开发组件会监听本地端口。**不要把来路不明的本地端口当作代理**去测试；
> 也不要把个人凭据目录里的任何文件读进抓取流程。

## 10. 判断"某篇学校到底有没有权限"：只认出版商页面的原话

2026-10-06 实测，两组对照：

- 笔者所在高校的机构身份是 **Springer <Region> eJournal Consortium**（集团采购），
  打开 nature.com 文章页时该标识会出现 → 说明机构通道是通的。
- **Primo/君武学术搜索的「在线全文」绿标不可靠**：Boyden 2005 在 Primo 显示"在线全文"，
  而 nature.com 明确返回 `Access to this article via Springer <Region> eJournal
  Consortium is not available.` → 以出版商页面为准。
- **机构识别与出口 IP 无关**（实测校外出口 IP，非校园网段，联盟标识照样出现）
  → "挂校园 VPN"不会改变某篇是否在订阅范围内。
- **必须带对照**：同批里挑一篇确认可下的做对照。若对照篇页面**没有任何付费墙提示**，
  说明它本身免费，"能下"并不证明有机构权限。
- 确认无权限后：走图书馆**文献传递**（<图书馆文献传递页> ），
  或登录 Primo 后试其「下载全文」指向的 ProQuest/EBSCO 聚合全文。

## 11. 交付"原文"要确认是期刊正式版，不是预印本

正式版页数常远少于预印本（IceCube Science 2013：正式版 9 页 vs 预印本 38 页）。正式版路径实测：

- Science：先 `fetch-page.mjs <文章页> --wait 20000` 过 Cloudflare，再抓
  `https://www.science.org/doi/pdf/<DOI>?download=true`
- IOP：`https://iopscience.iop.org/article/<DOI>/pdf`
- Nature 主刊：`https://link.springer.com/content/pdf/<DOI>`（仅免费篇直出 PDF）

预印本另存 `_arXiv` 后缀，两个版本并存并在交付清单里注明。

## 12. 验证要带对照实验

同一时刻、同一通道、同一 UA 下比较"N 篇待判定 + 1 篇已知可下"，才能把"权限问题"与"反爬问题"分开。
本次两组对照各推翻了一个错误结论。
