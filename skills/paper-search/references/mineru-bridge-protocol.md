# MinerU 桥接层：协议、产物映射与缓存（paper-search 附属说明）

> 本文是 `paper-search/SKILL.md`「MinerU 结构化解析」的外移正文。**需要时读**——SKILL.md 只保留一键启动、必踩的坑与 8 MB 上限。

## 调用链

```
read_pdf 工具
  -> dsh-pdf-mineru 插件 (provider = self-hosted-v2)
    -> 桥接层   http://127.0.0.1:18000   (mineru_v2_bridge.py)
      -> MinerU 4.0.10 API  http://127.0.0.1:18002
        -> 本地 ONNX 模型  C:\Users\<you>\.mineru\models\MinerU-4_models_onnx  (~818 MB)
```

启动：`<SKILLS_DIR>\paper-search\scripts\start-mineru-stack.cmd`
（**重启电脑后必须做一次**；必须经 `Start-Process cmd -ArgumentList '/c','<脚本.cmd>'` 包装，否则静默失败）。
脚本内部的 `timeout /t` 在无 stdin 时会打印「不支持输入重新定向」，属正常噪音、不影响启动。

## 为什么需要一个"桥接层"

插件按 **MinerU 旧式异步协议**调用自建服务：

```
POST /tasks              -> {task_id, status}
GET  /tasks/{id}         -> {status, queued_ahead}
GET  /tasks/{id}/result  -> {results: {<文件名>: {md_content, middle_json, content_list, ...}}}
```

而 **MinerU 4.0.10 只提供** `/v1/uploads` + `/v1/parse/jobs` 新协议，且 `mineru parse` CLI
只产出 markdown，**无法满足 read_pdf 对 layout / model-output / content-list 的硬性要求**。
`mineru_v2_bridge.py` 负责协议翻译与产物映射：

| 插件字段 | 4.x 产物 |
|---|---|
| `md_content` | `markdown` |
| `middle_json` | `middle_json` |
| `content_list` | `structured_content`（**必须拍平成数组**） |
| `model_output` | 精简摘要（同源，避免响应体积翻倍） |

## 三个必踩的坑（SKILL.md 已摘要，这里给完整判据）

1. **`--tier` 只能用 flash**：`basic`/`standard` 会报
   `Local parse-server is disabled. Use --tier flash or --remote.`
2. **`content_list` 必须是扁平数组**：插件 `readContentList` 只接受
   *顶层数组* 或 *含 `list`/`content_list` 数组的对象*；4.x 的 `structured_content`
   是 `{pages:[{page_idx, blocks:[...]}]}`，直接透传会报 `Malformed content-list artifact`。
3. **⚠️ 插件有内容寻址缓存**：`%USERPROFILE%\.dsh\cache\pdf-mineru`，
   缓存键是**文件 sha256**（不含页码/参数）。改了桥接层输出后**必须清空该目录**，
   否则 `read_pdf` 会一直复用旧结果、看起来"改了没用"：

   ```powershell
   Get-ChildItem "$env:USERPROFILE\.dsh\cache\pdf-mineru" -Force | Remove-Item -Recurse -Force
   ```

## 另外两条边界

4. **响应体积 8 MB 上限**：MinerU 的 markdown 会把每张图内联为 base64（实测占单页 95%），
   34 页论文会冲破上限。桥接层已自动把 base64 图片替换为 `<omitted>`；
   要看图请用 `view: page`（需 Poppler）或 `render.py` + `read_image`。
5. **本机未装 Poppler**（`pdfinfo`/`pdftoppm`）：`read_pdf` 的 `view: page`
   （本地查看原页、不消耗上游额度）不可用，图片块会显示 `Image ... unavailable`。
   看图一律走 `render.py` 渲染 PNG 再 `read_image`。
