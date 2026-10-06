# 全局环境冲突与 MinerU 安装事故（2026-10-04 实测澄清）

> 本文是 `paper-search/SKILL.md`「全局环境冲突的真相」的外移正文。**需要时读**——SKILL.md 只留结论。

## 结论先行：声明冲突 ≠ 功能损坏

MinerU 装在**全局 Python**（`%LOCALAPPDATA%\Programs\Python\Python311`），不是 venv。
安装时 pip 顺带升级了 7 个公共包：

| 包 | 安装前 | 安装后 |
|---|---|---|
| protobuf | 3.10.0 | 7.36.2 |
| h11 | 0.14.0 | 0.16.0 |
| fastapi | 0.115.6 | 0.142.2 |
| pydantic | 2.10.3 | 2.13.5 |
| pydantic-core | 2.27.1 | 2.46.5 |
| starlette | 0.41.3 | 1.7.0 |
| click | 8.4.1 | 8.5.0 |

于是 `pip check` 报两条**声明冲突**：`blackboxprotobuf` 要 `protobuf==3.10.0`、`mitmproxy` 要 `h11<=0.14.0`。

**实测（2026-10-04）**：`mitmproxy`（`mitmdump 11.0.2` 可正常启动）、`blackboxprotobuf`、
`yfinance`、`onnxruntime`、`mineru` **全部可正常 import / 运行**。

⇒ 看到 `pip check` 报警时，**先花一分钟实测那个工具是否真的坏**，再决定动不动它。
不要据静态检查直接设计"隔离方案"（本次就是这么绕了一圈）。

## 不要用 pip 在空 venv 里装 MinerU

试过两次，**pip 的 resolvelib 会依赖回溯死循环**：单进程烧 **1100 秒 CPU**、零下载、
venv 目录大小停滞在 22 MB。原因是 MinerU 有 35 个直接依赖（gradio / opencv / onnxruntime / tokenizers…），
空环境里搜索空间爆炸；全局那次能装成是因为已有 205 个包可直接复用。

- 加约束文件（`-c`）**反而更糟**（约束越多回溯越深）。
- 若将来确实要隔离，请用 **`uv`**（Rust 解析器），不要用 pip。
- 还原旧版本清单：**该清单纯属历史记录，对应路径已不存在**。
  需要回滚请从备份或 `pip freeze` 日志重建，不要再去这个路径找。

## 启停脚本的两个坑

1. **`.cmd` 必须纯 ASCII**：zh-CN 的 cmd.exe 按 GBK 解析，中文（**包括中文用户名**）
   会让脚本报错。路径用 `%LOCALAPPDATA%`、`%TEMP%` 这类变量规避。
2. **不能写 `start "" prog args 1>"%LOGDIR%\x.out"`**：`start` 会误解析带引号+变量的重定向，
   **程序静默不启动**（症状：日志 0 字节、端口始终不开）。用 `1>nul 2>nul`
   （既避免误解析，又防止子进程继承 stdio 把调用方阻塞住）。

> 通用抓取侧的同类规则（`.cmd` 纯 ASCII、不要捕获 `.cmd` 输出）以 `web-research` 技能为准。
