---
name: paper-search
description: 学术论文检索与全文获取。三级策略：OpenAlex/Crossref/Semantic Scholar 元数据 API 秒级定位 DOI 与开放获取全文 → 真实浏览器穿透 Cloudflare 与 Elsevier JS 挑战，在 ScienceDirect、IEEE Xplore、知网、Springer、Wiley 等机构库检索 → 用 CDP Fetch 域抓 PDF 全文二进制 → 多模态精读；也用于判断某篇论文是否有合法可得副本（OA / 机构订阅 / 文献传递）并如实交付结论。当任务涉及文献检索、论文下载、PDF 直链、全文阅读、MinerU/read_pdf 结构化解析、付费墙与机构订阅判定、CDP 抓取、拿不到全文时怎么交付时使用。
disable-model-invocation: true
---

# 学术论文检索与全文获取

目标：拿到 **元数据 → 全文 → 可读内容**，按成本从低到高分三级，**不要一上来就开浏览器**。

> **动手前先看** `references/fulltext-chain-audit-2026-10-06.md`（逐工具实测矩阵、出版商通堵矩阵、缺口文献穷尽判定、六步降级 SOP）；需要时再读 `references/` 下的 `batch-fulltext-playbook-2026-10-06.md`（批量取原文 SOP）、`env-conflict-2026-10-04.md`（全局环境冲突）、`mineru-bridge-protocol.md`（MinerU 桥接协议）。

## 前置条件自检（先跑再动手）

| 依赖 | 自检 | 未就绪怎么办 |
|---|---|---|
| CDP 浏览器 | `(Invoke-WebRequest http://127.0.0.1:9222/json/version -UseBasicParsing).Content` 返回 JSON | 用下面的 cmd 包装启动 `start-edge.cmd` |
| MinerU 栈（`read_pdf`） | `Test-NetConnection 127.0.0.1 -Port 18000`（18002 同理） | 跑 `scripts\start-mineru-stack.cmd`（**重启后必做一次**）；**本机此刻两端口未监听 → 直接调 `read_pdf` 必失败** |
| 机构订阅 | 检索页出现 `Brought to you by: <学校名>` | 连校园 VPN / EasyConnect（`Get-NetAdapter` 看 Sangfor VNIC） |
| API key | `~/.dsh/.keys/` 下的 key 文件（s2 等） | 无 key 时 `meta.mjs` **跳过**该源并记进 `_sources`（见一级） |

**启动浏览器必须包一层**（2026-10-05 实测；直接 `Start-Process -FilePath <脚本>.cmd` 会**静默失败**：子进程不启动、端口不开、零报错）：

```powershell
Start-Process cmd -ArgumentList '/c','<SKILLS_DIR>\paper-search\scripts\start-edge.cmd' `
  -RedirectStandardOutput "$env:TEMP\edge-start.log" -WindowStyle Hidden
# 窗口默认在 (40,40)，便于人工过验证码/登录；无人值守用 $env:CDP_HIDDEN=1
```

> `.cmd` 必须纯 ASCII，也不要捕获其输出（`& x.cmd | Out-String` 会挂住调用方）——理由见 `web-research`。

## 最小可跑示例（一条 DOI 走完全链）

```powershell
$P = '<SKILLS_DIR>\paper-search\scripts'
node "$P\meta.mjs" --doi "10.1016/j.jtte.2026.04.001"         # 元数据 + oa 直链
node "$P\probe-article.mjs" "<文章页URL>" --out probe.json     # 定位 PDF 直链
node "$P\getpdf.mjs" "<pdf直链>" "out\paper.pdf"               # 浏览器网络层拦 PDF 二进制
python "$P\render.py" "out\paper.pdf" out --pages 1,2 --text   # 渲染 PNG（并给文本层）
# 再用 read_image 看 out\*.png；probe.json 含签名令牌，用完即删
```

## 三级策略（按顺序尝试）

### 一级：元数据 API（纯 HTTP，秒级，无需浏览器）

```powershell
node "$P\meta.mjs" "large language model autonomous driving" --limit 5
node "$P\meta.mjs" --doi "10.1016/j.jtte.2026.04.001"
```

同时查 OpenAlex / Crossref / Semantic Scholar，返回 `title / year / doi / cited / oa / venue / authors`。**先看 `oa` 字段**——有开放获取链接就直接抓，**后两级都不用走**。

> **S2 key 与降级行为**：key 取环境变量 `SEMANTIC_SCHOLAR_API_KEY` / `S2_API_KEY` 优先，其次 `~/.dsh/.keys/s2-api-key.txt`、`~/.dsh/.keys/s2-api-key.txt`；失败会**退避重试 2 次**；`--source all` 时**无 key 直接跳过 s2**（不再恒返 429），输出里给 `_sources = { ran, skippedNoKey, failed }`——**先读它再判断"某源没结果"是否真实**。

### 二级：开放获取直链（纯 HTTP）

arXiv、MDPI、PLOS、DOAJ、PubMed Central 等通常可直接下载：

```powershell
python -c "import urllib.request;open('paper.pdf','wb').write(urllib.request.urlopen(urllib.request.Request('https://arxiv.org/pdf/2303.18223v19',headers={'User-Agent':'Mozilla/5.0'}),timeout=120).read())"
```

> 实测 arXiv 走 python(OpenSSL) 可下 5.8MB PDF，但**慢**（约 100 秒）；连校园 VPN 后国际站明显加速。

### 三级：机构数据库 + 浏览器（付费全文，最重）

> **检索页优先 `web_fetch`**（2026-10-04 起后端为 Playwright，实测 Springer 一次返回 20 条）；只有 **PDF 二进制 / 登录态 / 截图** 才走浏览器链路。前提：校园 VPN / 机构 IP 认证在线。

```powershell
# 检索 —— ⚠️ fetch-page.mjs 没有 --out：传了会被静默忽略、exit 0 但文件不生成；落盘必须 shell 重定向
node <SKILLS_DIR>\web-research\scripts\fetch-page.mjs "<检索URL>" --wait 10000 --filter "pii|document|article" > sd-search.json
# 拿到 PDF 直链后，按「最小可跑示例」的 probe/getpdf/render 三步走
```

**脚本真实 CLI（别混用，参数写错会 exit 2 或产出空文件）**：

| 脚本 | 参数 | 备注 |
|---|---|---|
| `fetch-page.mjs`（属 `web-research`） | `<url>` `--wait` `--filter` `--readable` `--max` | **无 `--out`**，落盘用 `>`；只有漏掉 URL 才 exit 2 |
| `probe-article.mjs` | `<文章页URL>` `--out` | 产出 PDF 直链与签名参数 |
| `getpdf.mjs` | `<pdf直链> <outPath>` | **位置参数**，没有 `--out` |
| `render.py` | `<pdf> <outDir> [--pages] [--scale] [--text]` | 产出 PNG（+ 文本层），详见示例 |
| `meta.mjs` | `"<关键词>"` / `--doi`，`--limit` `--source` | `_sources` 见一级 |

## 各库检索 URL 模式与实测状态

| 数据库 | 检索 URL | 实测状态 |
|---|---|---|
| ScienceDirect | `sciencedirect.com/search?qs=` | ✅ 有头 Edge（显示 `Brought to you by: the author's institution`） |
| Springer Nature Link | `link.springer.com/search?query=` | ✅ `web_fetch` 直出（实测 20 条） |
| IEEE Xplore | `ieeexplore.ieee.org/search/searchresult.jsp?queryText=` | ✅ 有头 Edge（headless 被 418 拦） |
| 中国知网 CNKI | `kns.cnki.net` 站内检索 | ⚠️ **滑块验证**，需有头 Edge 人工过一次 |
| Wiley | `onlinelibrary.wiley.com/action/doSearch?AllField=` | ⚠️ 站点慢，`web_fetch` 易 30s 超时 |

另：Oxford / Emerald 站点慢、`?q=` 常被忽略；EBSCO 需**从图书馆门户进**。

**通用打法**：先试 `web_fetch`；超时/验证就用有头 Edge 人工过一次，再 `fetch-page.mjs` 抓结果、`getpdf.mjs` 拿 PDF。

## 为什么纯 HTTP 抓不到付费全文（必读）

| 障碍 | 现象 | 原因 |
|---|---|---|
| Cloudflare | 403 / "Just a moment" | `cf_clearance` 与 TLS 指纹 + UA 绑定，换客户端即失效 |
| Elsevier CRA 挑战 | 200 却返回 `<meta refresh ... cra_js_challenge>` | 挑战页需执行 JS，`fetch` 不执行 JS |
| CloudFront 校验 | 200 却返回 "Security verification" HTML | 裸请求签名直链被拦 |
| PDF 查看器截流 | `Network.getResponseBody` 只得 348B 占位 HTML | Edge 内置查看器接管了导航响应 |

**所以下载必须由浏览器发起、并在网络层拦截**——即 `getpdf.mjs` 里 `Fetch.enable({requestStage:'Response'})` 的做法。ScienceDirect 典型重定向链：
`pdfft?md5=…`（挑战页）→ `pdfft?crasolve=1&r=…`（JS 挑战已解）→ `pdf.sciencedirectassets.com/…/main.pdf`（application/pdf，**在这里命中并落盘**）。

> 「检索」与「取全文」是**两条独立通道**：订了刊 ≠ 有程序化/TDM 入口。

## MinerU 结构化解析（`read_pdf` 的前提）

`dsh-pdf-mineru` 插件接了本地 MinerU 引擎：`read_pdf` / `async_parse_pdf` 做**结构化**解析（标题层级、表格、公式、版面 bbox、块级 ID）。**必须先起栈**，否则工具报错——那不是 PDF 损坏：

```cmd
<SKILLS_DIR>\paper-search\scripts\start-mineru-stack.cmd
```

> 启动同样要 cmd 包装（见「前置条件」）；脚本内 `timeout /t` 打印「不支持输入重新定向」属正常噪音。

**必踩的坑**：
1. **`--tier` 只能用 flash**（`basic`/`standard` 报 `Local parse-server is disabled…`）；**`content_list` 必须是扁平数组**——4.x 的 `structured_content` 是 `{pages:[{page_idx,blocks:[...]}]}`，直传报 `Malformed content-list artifact`。
2. **⚠️ 内容寻址缓存必须清**（`$env:USERPROFILE\.dsh\cache\pdf-mineru`，键=文件 sha256，不含页码/参数）：改了桥接层输出后不清，`read_pdf` 会一直复用旧结果、看着"改了没用"：

   ```powershell
   Get-ChildItem "$env:USERPROFILE\.dsh\cache\pdf-mineru" -Force | Remove-Item -Recurse -Force
   ```

3. **8 MB 上限 / 无 Poppler**：MinerU 把每张图内联 base64（占单页 95%），桥接层已替换为 `<omitted>`；`view: page` 依赖 Poppler（本机未装）。**看图一律 `render.py` + `read_image`**。

## 能力边界（做不到什么）

- **拿不到**：Nature 子刊、IOPscience（机器人验证）、APS/PRL、未配 key 的 Springer/Scopus/ScienceDirect 程序化入口、ProQuest/EBSCO 聚合全文；无 Poppler → `view: page` 不可用，MinerU 未起栈 → `read_pdf` 全系不可用。
- **不做**：绕付费墙、代理/VPS 通道、批量下载；拿不到就如实交付"OA 有无 + 文献传递路径"，**不用别的论文充数**。
- **"程序抓不到" ≠ "这篇不开放"**：403 只说明自动化被拦（PMC 就是程序 403、人点正常）。交付必须区分「经 OpenAlex/Unpaywall 证实无 OA 版本」与「本机未获取」。

## 会静默失败的地方

| 写法 | 后果 |
|---|---|
| `Start-Process -FilePath <脚本>.cmd` | 子进程不启动、端口不开、**零报错** |
| `fetch-page.mjs … --out x.json` | `--out` 被忽略，**exit 0 但文件不生成** |
| 改了桥接层却不清缓存 | 内容寻址缓存复用旧结果，看着"改了没用" |
| `Stop-Process -Force` / `taskkill /F /PID` 关调试实例 | 报 `Access is denied` 的**假清理**，进程仍在 |

## 批量取某个主题的原文：固定顺序

> 教训（2026-10-06 诺奖取原文）：**先批量查清可获取性再下载**才快；边查边下、反复探测、还并行委派同一批文献会把时间翻倍。**完整 11 条 SOP 见 `references/batch-fulltext-playbook-2026-10-06.md`。**

1. **优先用 WoS MCP**（`mcp__wos__*`，实测 23 工具 / 16 平台）：`get_paper_by_doi(platform="all")` 一次聚合 WoS+PubMed+S2+Crossref；`download_paper(platform="arxiv"/…)` 直下 PDF。❌ `download_public_paper("publisher")` / `discover_paper_access` 对 Nature 返 `restricted_target`，`search_springer/scopus/sciencedirect` 缺 key——别浪费轮次。
2. **先拿权威清单再动手**（官方页面 / 综述 / 新闻稿点名的 Key publications）。
3. **先批量查状态再下载**：OpenAlex `works/doi:<DOI>`（看 `open_access` 与 **`locations` 全量数组**，机构仓库版本只在这里）+ Unpaywall `v2/<DOI>?email=`；`oa_status=closed` 且无 locations → "无合法 OA"。
4. **公开渠道优先**：arXiv > PMC（`europepmc.org/articles/<PMCID>?pdf=render`，**必须浏览器发起，纯 HTTP 一律 403**）> 出版商 OA。
5. **只剩付费论文才动浏览器**：Cloudflare 挑战页用 `fetch-page.mjs <文章页> --wait 30000` 等 title 变真实标题，再取 `.../doi/pdf/<DOI>` 交给 `getpdf.mjs`。
6. **交付确认是正式版**（正式版页数常远少于预印本，IceCube 2013：9 页 vs 38 页）；预印本另存 `_arXiv` 后缀。

## 机构权限判定（只认出版商原话 + 必须带对照）

笔者所在高校的机构身份是 **Springer <Region> eJournal Consortium**（集团采购）；nature.com 出现该标识即说明通道是通的，且**与出口 IP 无关**（实测校外出口 IP，标识照样出现）。
**Primo / 君武的「在线全文」绿标不可靠**（Boyden 2005 在 Primo 显示"在线全文"，nature.com 却返回 `Access to this article via … is not available.`）→ 只认出版商页面原话。判定**必须带对照**：对比一篇确认可下的；若对照篇无付费墙提示，说明它本身免费，"能下"不证明有机构权限。确认无权限后走**文献传递**（`<图书馆文献传递页>`）或 Primo 指向的 ProQuest/EBSCO 聚合全文。

## 硬约束

1. **`md5` / 签名令牌有时效**：过期就重新 `probe-article.mjs`，不要复用旧链接。
2. **关调试实例用 `node "$P\stop-edge.mjs"`**（CDP `Browser.close`，实测 8 进程 → 0）；**不要 `taskkill /F /IM msedge.exe`**（会连你自己的 Edge 一起杀），也**不要 `Stop-Process -Force` / `taskkill /F /PID`**（对调试实例一律 `Access is denied` 的假清理）。
3. **敏感 Cookie 不外泄**：`SD_REMOTEACCESS`、`cf_clearance` 等不写进对话或日志；`probe.json` 用完即删。
4. **绝不使用代理 / VPS**：一律**直连**。机构识别靠的是联盟会话、与出口 IP 无关（见「机构权限判定」），换代理既无益、也让访问路径失去可审计性；也不要把来路不明的本地端口当代理测试。
5. **不批量下载、不绕过付费墙**，尊重出版商条款与学校许可范围。
6. 沙箱 `workspace-write` 下 pwsh 的 schannel TLS 全挂（`SEC_E_NO_CREDENTIALS`），别据此判断"被墙"。

## 故障排查

| 症状 | 处置 |
|---|---|
| `CDP 端口不可用` | 先跑 `start-edge.cmd`（必须 cmd 包装） |
| `read_pdf` 连接错误 / 解析失败 | 跑 `start-mineru-stack.cmd`；改过桥接层还要清 `pdf-mineru` 缓存 |
| 检索页 403 / `challenge` | 确认有头模式；让用户在弹出窗口手动过一次验证 |
| `getpdf` 只看到 HTML 挑战页 | `md5` 过期 → 重跑 `probe-article.mjs` |
| 某源没结果 / 元数据超时 | 看 `_sources`（`failed` / `skippedNoKey`），换 `--source` 或连校园 VPN 重试 |

---

## 「全局环境冲突」的真相（一句话版）

MinerU 装在**全局 Python**，安装时顺带升级了 7 个公共包（protobuf / h11 / fastapi / pydantic / pydantic-core / starlette / click），因此 `pip check` 报两条**声明冲突**（`blackboxprotobuf` 要 `protobuf==3.10.0`、`mitmproxy` 要 `h11<=0.14.0`）。

**⚠️ 声明冲突 ≠ 功能损坏**：实测 `mitmdump 11.0.2`、`blackboxprotobuf`、`yfinance`、`onnxruntime`、`mineru` 全部可正常跑。**看到 `pip check` 报警，先花一分钟实测那个工具是否真坏**，再决定动不动它。别用 pip 在空 venv 里装 MinerU（resolvelib 回溯死循环）；旧回滚清单 `(已删除的历史回滚清单，不再是有效路径)` **已删除、本机不存在**。包版本表、事故经过、`.cmd` 两个坑见 `references/env-conflict-2026-10-04.md`。

## 维护须知

**只有改 `SKILL.md` 才热更新**；改 `scripts/`、`references/` 需**新会话**才被读到。
