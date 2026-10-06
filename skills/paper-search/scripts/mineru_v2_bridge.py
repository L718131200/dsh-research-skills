#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""MinerU v2 /tasks 协议桥接层 (v2: 走 4.x HTTP API)

背景
----
dsh-pdf-mineru 插件的 `self-hosted-v2` provider 按 MinerU 旧式异步协议调用：
    POST /tasks                     -> {task_id, status}
    GET  /tasks/{id}                -> {status, queued_ahead?}
    GET  /tasks/{id}/result         -> {results: {<文件名|去扩展名>: {md_content, middle_json, ...}}}
而本地安装的 MinerU 4.0.10 只提供 /v1/uploads + /v1/parse/jobs 新协议，且
`mineru parse` CLI 只产出 markdown，无法满足 read_pdf 对
layout / model-output / content-list 三类 artifact 的硬性要求。

本桥接层把旧协议翻译成 4.x HTTP API 调用，产物映射：
    md_content    <- markdown
    middle_json   <- middle_json
    content_list  <- structured_content
    model_output  <- structured_content (兜底)

端口
----
默认 18000（插件 self-hosted-v2 默认 baseURL）。
内部依赖 mineru-api 解析服务，默认 18002（本脚本不负责启动它）。

启用步骤
--------
    mineru-api --host 127.0.0.1 --port 18002 --tier flash
    python mineru_v2_bridge.py --port 18000
"""
import argparse
import json
import os
import sys
import threading
import time
import uuid

import requests
import urllib3
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import JSONResponse

urllib3.disable_warnings()
sys.stdout.reconfigure(encoding="utf-8")

MINERU_BASE = os.environ.get("MINERU_API_BASE", "http://127.0.0.1:18002")
TIER = "flash"          # basic/standard 需要额外的本地 parse-server（默认 disabled）
OUTPUT_FORMATS = ["markdown", "middle_json", "structured_content"]

TASKS = {}
TASKS_LOCK = threading.Lock()

app = FastAPI(title="MinerU v2 Bridge", version="2.0.0")


def _http(method, path, **kw):
    kw.setdefault("timeout", 300)
    return requests.request(method, MINERU_BASE + path, **kw)


def _upload(path, name):
    """上传单个文件, 返回 4.x 的 file_id"""
    size = os.path.getsize(path)
    up = _http("POST", "/v1/uploads", json={
        "filename": name, "bytes": size,
        "mime_type": "application/pdf", "purpose": "parse"}).json()
    uid = up["id"]
    with open(path, "rb") as fh:
        _http("PUT", "/v1/uploads/%s/content" % uid, data=fh,
              headers={"Content-Type": "application/octet-stream"})
    done = _http("POST", "/v1/uploads/%s/complete" % uid, json={}).json()
    return done["file"]["id"]


def _to_content_list(structured):
    """把 4.x 的 structured_content 转成插件要求的 content-list 扁平数组。

    插件 readContentList 的校验：顶层必须是数组（或对象的 list/content_list 字段为数组），
    每项为对象，page_idx 若存在须为非负整数，type 若存在须为字符串。
    structured_content 是 {pages:[{page_idx, blocks:[...]}]}，需要拍平。
    """
    if isinstance(structured, list):
        return structured
    if not isinstance(structured, dict):
        return []
    pages = structured.get("pages")
    if not isinstance(pages, list):
        # 已经是 {list: [...]} 或 {content_list: [...]} 形态则直接透传
        for key in ("list", "content_list"):
            if isinstance(structured.get(key), list):
                return structured[key]
        return []
    out = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        pidx = page.get("page_idx", 0)
        if not (isinstance(pidx, int) and pidx >= 0):
            pidx = 0
        for blk in (page.get("blocks") or []):
            if not isinstance(blk, dict):
                continue
            item = {"type": str(blk.get("type") or "text"), "page_idx": pidx}
            if blk.get("content") is not None:
                item["text"] = blk.get("content")
            if blk.get("bbox") is not None:
                item["bbox"] = blk.get("bbox")
            if blk.get("level") is not None:
                item["text_level"] = blk.get("level")
            out.append(item)
    return out


def _strip_base64(md):
    """剥离 markdown 里的 base64 内联图片。

    MinerU 的 markdown 会把每张图内联成 data:image/...;base64,<几十KB>，
    实测占单页 markdown 体积的 95%；34 页论文会因此冲破插件 8MB 的响应上限。
    图片本体对文本抽取无价值，替换为占位符即可（需要看图走 view:page 或 paper-search 的渲染脚本）。
    """
    import re
    return re.sub(r"(data:image/[a-zA-Z0-9.+-]+;base64,)[A-Za-z0-9+/=\s]{200,}",
                  r"\1<omitted>", md)


def _artifact(output_files, key, as_json=False):
    ref = (output_files or {}).get(key)
    if not ref:
        return None
    raw = _http("GET", "/v1/files/%s/content" % ref["file_id"]).text
    if not as_json:
        return raw
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return raw


def _run_parse(task_id):
    task = TASKS[task_id]
    try:
        with TASKS_LOCK:
            task["status"] = "processing"
        entries = []
        for item in task["files"]:
            item["file_id"] = _upload(item["path"], item["name"])
            entry = {"source": {"type": "file_id", "file_id": item["file_id"]}}
            if task.get("page_range"):
                entry["page_range"] = task["page_range"]
            entries.append(entry)

        job = _http("POST", "/v1/parse/jobs", json={
            "files": entries, "tier": task["tier"],
            "output_formats": OUTPUT_FORMATS}).json()
        job_id = job["job_id"]
        task["job_id"] = job_id

        state = job
        for _ in range(task["timeout_s"] // 2):
            time.sleep(2)
            state = _http("GET", "/v1/parse/jobs/%s" % job_id).json()
            if state.get("status") in ("completed", "failed", "cancelled"):
                break

        results = {}
        if state.get("status") == "completed":
            for f in state.get("files", []):
                of = f.get("output_files") or {}
                content = _artifact(of, "structured_content", as_json=True)
                flat = _to_content_list(content)
                item = {
                    "md_content": _strip_base64(_artifact(of, "markdown") or ""),
                    "middle_json": _artifact(of, "middle_json", as_json=True),
                    "content_list": flat,
                    # model_output 与 content_list 同源，这里只给精简摘要，避免响应体积翻倍
                    "model_output": ({"pages": len(content.get("pages", []))}
                                     if isinstance(content, dict) else {}),
                }
                # 只写一个键：插件的 findFileResult 先按 file.name 查，单文件时也会退回唯一键
                results[f.get("name") or "document.pdf"] = item
            with TASKS_LOCK:
                task["status"] = "completed"
                task["results"] = results
        else:
            errs = [ (f.get("error") or {}).get("message", "") for f in state.get("files", []) ]
            with TASKS_LOCK:
                task["status"] = "failed"
                task["error"] = "; ".join([e for e in errs if e]) or ("job status=" + str(state.get("status")))
    except Exception as exc:  # noqa: BLE001
        with TASKS_LOCK:
            task["status"] = "failed"
            task["error"] = "%s: %s" % (type(exc).__name__, exc)


@app.post("/tasks")
async def create_task(
    files: list[UploadFile] = File(...),
    backend: str = Form("pipeline"),
    parse_method: str = Form("auto"),
    lang_list: str = Form("ch"),
    formula_enable: str = Form("true"),
    table_enable: str = Form("true"),
    start_page_id: str = Form(None),
    end_page_id: str = Form(None),
    return_md: str = Form("true"),
    return_middle_json: str = Form("false"),
    return_model_output: str = Form("false"),
    return_content_list: str = Form("false"),
    return_images: str = Form("false"),
):
    task_id = uuid.uuid4().hex
    work = os.path.join(os.environ.get("TEMP", "."), "mineru-v2-bridge", task_id)
    os.makedirs(work, exist_ok=True)

    saved = []
    for uf in files:
        name = os.path.basename(uf.filename or "input.pdf")
        dst = os.path.join(work, name)
        with open(dst, "wb") as fh:
            while True:
                chunk = uf.file.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
        saved.append({"name": name, "path": dst})

    page_range = None
    if start_page_id not in (None, "", "null") and end_page_id not in (None, "", "null"):
        try:
            page_range = "%d-%d" % (int(start_page_id) + 1, int(end_page_id) + 1)
        except (TypeError, ValueError):
            page_range = None

    tier = TIER
    if str(backend).lower().startswith("vlm"):
        tier = "advanced"

    with TASKS_LOCK:
        TASKS[task_id] = {
            "status": "queued", "files": saved, "results": {}, "error": None,
            "tier": tier, "page_range": page_range, "timeout_s": 900, "job_id": None,
        }
    threading.Thread(target=_run_parse, args=(task_id,), daemon=True).start()
    return JSONResponse({"task_id": task_id, "status": "queued"}, status_code=200)


@app.get("/tasks/{task_id}")
async def get_task(task_id: str):
    task = TASKS.get(task_id)
    if task is None:
        return JSONResponse({"detail": "task not found"}, status_code=404)
    body = {"status": task["status"], "queued_ahead": 0}
    if task.get("error"):
        body["error"] = task["error"]
    return body


@app.get("/tasks/{task_id}/result")
async def get_result(task_id: str):
    task = TASKS.get(task_id)
    if task is None:
        return JSONResponse({"detail": "task not found"}, status_code=404)
    if task["status"] not in ("completed", "failed"):
        return JSONResponse({"detail": "task not finished", "status": task["status"]}, status_code=409)
    return {"results": task["results"], "status": task["status"], "error": task.get("error")}


@app.get("/health")
async def health():
    upstream = "unknown"
    try:
        upstream = _http("GET", "/v1/health", timeout=10).json().get("version", "?")
    except Exception:  # noqa: BLE001
        upstream = "unreachable"
    return {"status": "ok", "bridge": "mineru-v2/2.0", "upstream": upstream,
            "upstream_base": MINERU_BASE, "tier": TIER, "tasks": len(TASKS)}


def main():
    global MINERU_BASE, TIER
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18000)
    ap.add_argument("--mineru-base", default=MINERU_BASE)
    ap.add_argument("--tier", default=TIER)
    args = ap.parse_args()

    MINERU_BASE = args.mineru_base.rstrip("/")
    TIER = args.tier

    import uvicorn
    print("[bridge] 监听 http://%s:%d  ->  MinerU %s (tier=%s)" % (args.host, args.port, MINERU_BASE, TIER))
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
