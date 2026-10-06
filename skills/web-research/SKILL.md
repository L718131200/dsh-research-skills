---
name: web-research
description: 超越内置 web_search/web_fetch 的网页检索与抓取：驱动真实 Edge/Chrome（CDP）打开任意页面，穿透 Cloudflare 与 JS 挑战、复用登录态、抓取 JavaScript 渲染内容、做站内搜索与多引擎检索、整页截图、启发式正文提取。当内置 web_fetch 拿不到内容（403/人机验证/空白页/被截断）、需要登录后才能看的页面、需要站内搜索或补充搜索源、需要网页截图取证时使用。
---

# 网页检索与抓取（实用增强版）

内置 `web_search` / `web_fetch` 覆盖常见公开网页，但有明确边界。本技能补齐它们做不到的部分。

## 内置工具的真实边界（先判断该不该换工具）

| 情况 | 内置 `web_fetch` 的表现 | 改用本技能 |
|---|---|---|
| 普通静态网页 | ✅ 正常 | 不必 |
| JavaScript 渲染的 SPA | ✅ 已支持（2026-10-04 起） | 不必 |
| 学术数据库检索页 | ✅ 已支持（Springer 实测一次 20 条） | 不必 |
| PDF 文件内容 | ❌ 触发 `Download is starting` | ✅（见 `paper-search` 技能） |
| 主机名解析到非公网 IP | ❌ 拒绝（防 SSRF） | ✅ |
| 需登录态的页面 | ❌ 无会话 | ✅ 复用浏览器 profile |
| 需要截图取证 | ❌ 无此能力 | ✅ `shot.mjs` |
| 需要站内/多引擎搜索 | ❌ 无此能力 | ✅ `search.mjs` |
| 超长页面 | ⚠️ 有上限（以 GUI 里 `dsh-web-fetch-playwright` 当前配置为准，约 10 万字符） | ✅ `--max` 控制 |

> **本机现状**：内置 `web_fetch` 后端已换成 `dsh-web-fetch-playwright`（Playwright + Readability，headless shell，45s 超时；并发：本地 4 浏览器 / CDP 50 标签页）。所以**先试 `web_fetch`**；若 headless 被反爬拦截，可在 GUI 的 **插件页 → dsh-web-fetch-playwright** 把后端切到 **CDP**，复用 `start-edge.cmd` 起的有头 Edge（带登录态、抗识别更强）——**热生效，无需重启**。

## 前置条件（每步都能自检）

1. 本机有 Edge 或 Chrome。
2. 启动常驻浏览器（**必须有头**，无头会被反爬识别）。`.cmd` 必须用 `cmd /c` 包装：

```powershell
Start-Process cmd -ArgumentList '/c','<SKILLS_DIR>\web-research\scripts\start-edge.cmd' -RedirectStandardOutput "$env:TEMP\edge-start.log" -WindowStyle Hidden
# 自检（约 1 秒内返回 JSON 才算起来了）：
(Invoke-WebRequest http://127.0.0.1:9222/json/version -UseBasicParsing).Content
```

> ⚠️ **不要**直接 `Start-Process -FilePath start-edge.cmd`（实测浏览器不启动、零报错），**也不要**裸 `& start-edge.cmd`（被执行策略拒绝）、**更不要** `& start-edge.cmd | Out-String` 这类捕获输出的写法（浏览器继承管道句柄，调用方阻塞到浏览器关闭）。`.cmd` 必须保持**纯 ASCII**：zh-CN 的 cmd.exe 按 GBK 解析，中文注释会让脚本报错。

用独立 profile（默认 `%TEMP%\dsh-edge-cdp`），不动你自己的浏览器数据；需登录的站点**让用户在这个窗口里手动登录一次**，会话长期保存在该 profile 中。要改用你自己的 profile：`start-edge.cmd "<你的 Edge User Data 路径>"`——代价是与正在运行的 Edge 抢占同一 profile 而失败，操作痕迹也会混入真实浏览数据。

## 最小可跑示例（5 分钟）

```powershell
# 1) 启动 + 自检：用上面「前置条件」的两条命令
# 2) 抓页面（fetch-page.mjs 没有 --out，存盘必须 shell 重定向）
node <SKILLS_DIR>\web-research\scripts\fetch-page.mjs "<url>" --wait 9000 > page.json
# 3) 看 challenge 字段：true = 仍是人机验证页，让用户在窗口里手动过一次
# 4) 要图存证
node <SKILLS_DIR>\web-research\scripts\shot.mjs "<url>" "out.png" --full --width 1440
```

## 用法

### 1. 抓页面

| 参数 | 作用 |
|---|---|
| `--wait <ms>` | 等 JS 渲染，慢站给 9000+ |
| `--readable` | 启发式正文提取 |
| `--filter "<正则>"` | 只要匹配的链接，如 `"article\|doi"` |
| `--max <n>` | 正文字符上限；超出时改用 `--readable`，或按锚点分次抓（`"<url>#section-3"`） |

```powershell
node <SKILLS_DIR>\web-research\scripts\fetch-page.mjs "<url>" --readable --max 50000 > r.json
```

输出 JSON：`title / finalUrl / textLen / challenge / text / links`。**先看 `challenge`**：为 `true` 说明仍是人机验证页。
**`fetch-page.mjs` 没有 `--out`**：传了会被**静默忽略**（exit 0 但文件不生成）；落盘只能用 `> out.json`，只有漏掉 URL 位置参数才 exit 2。

### 2. 检索（补充 web_search）

```powershell
node <SKILLS_DIR>\web-research\scripts\search.mjs "关键词" --engine bing --limit 10
```

支持 `bing` / `baidu` / `ddg`；`scholar` 脚本虽接受但**在本机不可用**（人机验证/连接超时），学术检索改用 `paper-search` / `lit-review` 的元数据 API。用于：内置搜索无结果、要指定引擎、要站内搜索（把 `site:example.com 关键词` 当查询词）、要登录态下的搜索结果。

### 3. 截图取证

```powershell
node <SKILLS_DIR>\web-research\scripts\shot.mjs "<url>" "out.png" --full --width 1440
```

截图后用 `read_image` 查看。**本机 `vision_*` 外部视觉服务会长时间超时且不快速失败，不要作为主路径**；需要更强的图像处理用 `read_image` + `paper-search` 的 `render.py`。

## 能力边界（做不到什么）

- **不做 PDF 二进制**：PDF 直链、机构库全文走 `paper-search`（用 CDP `Fetch` 域拦截响应；其脚本自带 CDP 依赖，可独立使用）。
- **不做学术元数据**：DOI/被引/收录判定走 `lit-review` 的 `lit_search.py`、`paper-search` 的 `meta.mjs` 或 `wos-research`。
- **登录态取决于用户手动登录一次**：本技能不代填凭据、不绕付费墙。
- 系统代理保持关闭、**一律直连**；不要拿来路不明的本地端口当代理。

## 硬约束

1. **关闭调试实例**用 `node <SKILLS_DIR>\paper-search\scripts\stop-edge.mjs`（走 CDP `Browser.close`，实测 8 进程 → 0）。**不要** `taskkill /F /IM msedge.exe`（会杀掉用户自己的浏览器）；**也不要**用 `Stop-Process -Force` / `taskkill /F /PID` 对调试实例收尾——一律报 `Access is denied`，是**假清理**。
2. **沙箱模式会影响网络诊断结论**：`workspace-write` 下 pwsh 的 schannel 栈（curl/.NET）因凭据受限而 TLS 全挂，报 `SEC_E_NO_CREDENTIALS` / "基础连接已经关闭"，**看起来像被墙**。判断连通性用 python（OpenSSL）或本技能的浏览器方式。
3. **有头是硬要求**：无头模式 UA 含 `HeadlessChrome`，会被 IEEE（418）、Cloudflare 系列站点识别。
4. 抓取遵守目标站点的 robots 与使用条款；涉及登录态的操作需用户授权。

## 会静默失败（不报错但结果不对）

| 写法 | 实际发生 |
|---|---|
| `Start-Process -FilePath x.cmd` | 浏览器不启动、零报错；必须 `cmd /c` 包装 |
| `fetch-page.mjs --out x.json` | exit 0，文件不生成；存盘只能用 `> x.json` |
| `Stop-Process -Force` / `taskkill /F /PID` | 报 `Access is denied`，浏览器其实还活着（假清理） |
| `.cmd` 里写中文 | cmd.exe 按 GBK 解析，脚本报错（保持纯 ASCII） |

## 故障排查

| 症状 | 处置 |
|---|---|
| `CDP 端口 9222 不可用` | 先按 `cmd /c` 包装跑 `start-edge.cmd`，再查 `/json/version` |
| `challenge: true` | 让用户在弹出的窗口手动过一次验证；确认没有 `--headless` |
| 抓到空内容 | 加大 `--wait`（SPA 渲染慢）；或先 `--readable` |
| 结果是登录页 | 在技能浏览器窗口里登录一次，profile 会记住 |
| 端口被占用 | 设 `CDP_PORT` 环境变量并同步传给各脚本 |
| 截图/图像分析卡十几分钟 | 外部 `vision_*` 服务超时；改用 `read_image` |

## 维护须知

只有改 `SKILL.md` 才**热更新**；改 `scripts/`、`references/` 需新开会话才会被读到。
