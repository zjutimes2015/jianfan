#!/usr/bin/env python3
"""整本书翻译流水线（英→中）：
EPUB/TXT → 抽章节段落 → 术语表先行 → AI 翻译（外部步骤）→ 中文 EPUB/TXT（纯译文或中英对照）。

用法:
  translate_book.py extract <book.epub|book.txt> <outdir>   # 输出 chunks.json（段落级）
  translate_book.py build <chunks.json> <书名> <outdir> [--bilingual]
      # chunks.json 里每段须有 "zh" 字段（译文）；--bilingual 输出中英对照

AI 翻译是外部步骤：把 chunks.json 交给 LLM 逐段翻译并回填 "zh"，
翻译前先从全书抽人名/地名/术语表，全书统一。生产版将接 LLM API 自动完成。
"""
import json
import os
import re
import sys


def extract_epub(path):
    import html as html_mod
    from ebooklib import epub
    book = epub.read_epub(path)
    chapters = []
    for item in book.get_items_of_type(9):  # ITEM_DOCUMENT
        raw = item.get_content().decode("utf-8", errors="ignore")
        blocks = re.findall(r"<(?:p|h1|h2|h3)[^>]*>(.*?)</(?:p|h1|h2|h3)>", raw, re.S | re.I)
        paras = []
        for b in blocks:
            t = html_mod.unescape(re.sub(r"<[^>]+>", "", b)).strip()
            t = re.sub(r"\s+", " ", t)
            if t:
                paras.append(t)
        if paras:
            chapters.append({"file": item.file_name, "paras": paras})
    return chapters


def extract_txt(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        text = f.read()
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return [{"file": os.path.basename(path), "paras": paras}]


def extract(path, outdir):
    os.makedirs(outdir, exist_ok=True)
    chapters = extract_epub(path) if path.lower().endswith(".epub") else extract_txt(path)
    chunks = []
    for ci, ch in enumerate(chapters):
        for pi, p in enumerate(ch["paras"]):
            chunks.append({"id": f"c{ci}-p{pi}", "chapter": ci, "en": p, "zh": ""})
    out = os.path.join(outdir, "chunks.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"source": os.path.basename(path), "chunks": chunks}, f, ensure_ascii=False, indent=1)
    words = sum(len(c["en"].split()) for c in chunks)
    print(f"抽取完成: {len(chapters)} 章, {len(chunks)} 段, 约 {words} 英文词 -> {out}")


def build(chunks_path, title, outdir, bilingual=False):
    from ebooklib import epub
    os.makedirs(outdir, exist_ok=True)
    with open(chunks_path, encoding="utf-8") as f:
        data = json.load(f)
    chunks = [c for c in data["chunks"] if c.get("zh")]
    if not chunks:
        raise SystemExit("chunks.json 里没有任何已翻译段落（zh 为空）")
    lines = []
    for c in chunks:
        if bilingual:
            lines.append(c["en"])
        lines.append(c["zh"])
    txt_path = os.path.join(outdir, title + "-中文版.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(lines))
    book = epub.EpubBook()
    book.set_identifier("jianfan-tr-" + title)
    book.set_title(title + "（中文翻译版）")
    book.set_language("zh-CN")
    html = "<html><body>" + "".join(f"<p>{l}</p>" for l in lines) + "</body></html>"
    chap = epub.EpubHtml(title=title, file_name="content.xhtml", lang="zh-CN")
    chap.content = html
    book.add_item(chap)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chap]
    epub_path = os.path.join(outdir, title + "-中文版.epub")
    epub.write_epub(epub_path, book)
    print("TXT ->", txt_path)
    print("EPUB ->", epub_path)


if __name__ == "__main__":
    if sys.argv[1] == "extract":
        extract(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "build":
        build(sys.argv[2], sys.argv[3], sys.argv[4], "--bilingual" in sys.argv)
