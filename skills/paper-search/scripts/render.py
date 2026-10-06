#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""PDF -> PNG 渲染 + 文本抽取 (供多模态阅读用)

用法:
  python render.py <pdf> <outDir> [--pages 1,2,6] [--scale 2.2] [--text] [--text-out file.txt]

依赖: pypdfium2 (渲染, 自带二进制), pypdf (文本)
安装: python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pypdfium2 pypdf
"""
import argparse
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("outdir")
    ap.add_argument("--pages", default="1", help="页码, 1-based, 逗号分隔; all=全部")
    ap.add_argument("--scale", type=float, default=2.2, help="渲染倍率, 2.2 约 150dpi")
    ap.add_argument("--text", action="store_true", help="同时抽取文本")
    ap.add_argument("--text-out", default=None, help="文本输出路径")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)

    try:
        import pypdfium2 as pdfium
    except ImportError:
        print("缺少 pypdfium2: python -m pip install pypdfium2", file=sys.stderr)
        raise SystemExit(3)

    doc = pdfium.PdfDocument(args.pdf)
    total = len(doc)
    print("总页数: %d" % total)

    if args.pages.strip().lower() == "all":
        pages = list(range(total))
    else:
        pages = [int(x) - 1 for x in args.pages.split(",") if x.strip()]

    rendered = []
    for i in pages:
        if i < 0 or i >= total:
            print("跳过越界页: %d" % (i + 1), file=sys.stderr)
            continue
        img = doc[i].render(scale=args.scale).to_pil()
        out = os.path.join(args.outdir, "page%03d.png" % (i + 1))
        img.save(out)
        rendered.append(os.path.abspath(out))
        print("渲染 p%d -> %s %s" % (i + 1, out, img.size))

    if args.text:
        try:
            from pypdf import PdfReader
        except ImportError:
            print("缺少 pypdf, 跳过文本抽取", file=sys.stderr)
            raise SystemExit(0)
        reader = PdfReader(args.pdf)
        chunks = []
        for i in pages:
            if 0 <= i < len(reader.pages):
                t = reader.pages[i].extract_text() or ""
                chunks.append("===== page %d =====\n%s" % (i + 1, t))
        text = "\n\n".join(chunks)
        dest = args.text_out or os.path.join(args.outdir, "text.txt")
        with open(dest, "w", encoding="utf-8") as f:
            f.write(text)
        print("文本 -> %s (%d 字符)" % (os.path.abspath(dest), len(text)))
        preview = text[:800].replace("\n", " | ")
        print("预览: %s" % preview)

    for p in rendered:
        print("PNG: %s" % p)


if __name__ == "__main__":
    main()
