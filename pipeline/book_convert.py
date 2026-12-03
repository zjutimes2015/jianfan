#!/usr/bin/env python3
"""整本书转换流水线（三期原型）：
扫描版 PDF → 渲染页面 → Tesseract OCR（竖排繁体）→ AI 纠错（外部步骤）
→ OpenCC 繁转简 → EPUB + TXT。

用法:
  book_convert.py ocr <pdf> <outdir> [起始页] [结束页]   # 渲染+OCR，输出 raw.txt
  book_convert.py build <corrected.txt> <书名> <outdir>   # 纠错后文本 → 简体 EPUB/TXT

AI 纠错是外部步骤：把 raw.txt 交给 LLM 按上下文纠正错字（不改写内容），
存为 corrected.txt 后再跑 build。生产版将接 LLM API 自动完成。
"""
import subprocess
import sys
import os

TESSDATA = os.path.expanduser("~/tmp/tessdata")
OPENCC_JS = "/tmp/opencc-full.js"


def ocr(pdf, outdir, start=1, end=None):
    import fitz
    os.makedirs(outdir, exist_ok=True)
    doc = fitz.open(pdf)
    end = end or len(doc)
    for pno in range(start - 1, min(end, len(doc))):
        txt_path = os.path.join(outdir, f"page-{pno+1}.txt")
        if os.path.exists(txt_path) and os.path.getsize(txt_path) > 0:
            print(f"跳过已完成: 第{pno+1}页", flush=True)
            continue
        img = os.path.join(outdir, f"page-{pno+1}.png")
        if not os.path.exists(img):
            doc[pno].get_pixmap(dpi=300).save(img)
        r = subprocess.run(
            ["tesseract", img, "stdout", "--tessdata-dir", TESSDATA,
             "-l", "chi_tra_vert", "--psm", "5"],
            capture_output=True, text=True)
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(r.stdout.strip())
        print(f"OCR 完成: 第{pno+1}页 ({len(r.stdout)} 字)", flush=True)
    parts = []
    for pno in range(start - 1, min(end, len(doc))):
        txt_path = os.path.join(outdir, f"page-{pno+1}.txt")
        if os.path.exists(txt_path):
            with open(txt_path, encoding="utf-8") as f:
                parts.append(f"\n\n--- 第{pno+1}页 ---\n" + f.read())
    out = os.path.join(outdir, "raw.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    print("raw.txt ->", out, flush=True)


def to_simplified(text):
    js = (
        "const OpenCC=require(process.argv[1]);"
        "let d='';process.stdin.on('data',c=>d+=c).on('end',()=>{"
        "const c=OpenCC.Converter({from:'tw',to:'cn'});process.stdout.write(c(d));});"
    )
    r = subprocess.run(["node", "-e", js, OPENCC_JS],
                       input=text, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("OpenCC 转换失败: " + r.stderr[:300])
    return r.stdout


def build(corrected, title, outdir):
    from ebooklib import epub
    os.makedirs(outdir, exist_ok=True)
    with open(corrected, encoding="utf-8") as f:
        text = f.read()
    simp = to_simplified(text)
    txt_path = os.path.join(outdir, title + "-简体版.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(simp)
    book = epub.EpubBook()
    book.set_identifier("jianfan-" + title)
    book.set_title(title + "（简体转换版）")
    book.set_language("zh-CN")
    paras = [p.strip() for p in simp.split("\n") if p.strip()]
    html = "<html><body>" + "".join(f"<p>{p}</p>" for p in paras) + "</body></html>"
    chap = epub.EpubHtml(title=title, file_name="content.xhtml", lang="zh-CN")
    chap.content = html
    book.add_item(chap)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chap]
    epub_path = os.path.join(outdir, title + "-简体版.epub")
    epub.write_epub(epub_path, book)
    print("TXT ->", txt_path)
    print("EPUB ->", epub_path)


if __name__ == "__main__":
    if sys.argv[1] == "ocr":
        ocr(sys.argv[2], sys.argv[3],
            int(sys.argv[4]) if len(sys.argv) > 4 else 1,
            int(sys.argv[5]) if len(sys.argv) > 5 else None)
    elif sys.argv[1] == "build":
        build(sys.argv[2], sys.argv[3], sys.argv[4])
