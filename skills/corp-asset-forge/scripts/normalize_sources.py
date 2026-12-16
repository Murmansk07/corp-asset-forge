#!/usr/bin/env python3
"""Step 1b: Multi-format source normalization to canonical line-numbered Markdown (v2).

Supports:
- Office: .docx, .pptx (stdlib OOXML fallback), .xlsx (large-table statistical profiling!)
- PDF: .pdf (pypdf + pymupdf dual fallback, flags needs_ocr for scanned PDFs)
- Tables: .csv, .tsv (large-table statistical profiling!)
- IM & Email: .json/.jsonl chat logs, WeChat/WeCom multi-line .txt chats, .eml (strips quoted reply chains), .html/.htm
- Text: .md, .txt, .log
"""
from __future__ import annotations

import argparse
import csv
import email
import email.policy
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common import (
    dump_yaml_frontmatter,
    ensure_utf8_stdio,
    hamming_distance,
    load_pymupdf,
    read_text_auto,
    safe_filename,
    sha256_file,
    simhash64,
)

LARGE_TABLE_THRESHOLD = 120
SAMPLE_ROWS_LARGE_TABLE = 50


def _md_escape_cell(val: Any) -> str:
    if val is None:
        return ""
    return str(val).replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()


def _try_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _profile_large_table(header: List[str], data_rows: List[List[Any]]) -> str:
    """Compute compact statistical profile for large tables (>120 rows) so LLM sees full dataset patterns."""
    n = len(data_rows)
    lines = [
        f"### 表级统计画像（全量 {n} 行 × {len(header)} 列）",
        "",
        "| 字段名 | 非空率 | 唯一值数 | 高频 Top-5 / 数值分布 |",
        "|---|---|---|---|",
    ]
    for c_idx, col_name in enumerate(header):
        col_vals = [str(r[c_idx]).strip() for r in data_rows if c_idx < len(r) and r[c_idx] is not None and str(r[c_idx]).strip() != ""]
        non_null_pct = len(col_vals) / n * 100.0 if n else 0.0
        uniq = len(set(col_vals))

        nums = [v for v in (_try_float(x) for x in col_vals) if v is not None]
        if len(nums) >= max(len(col_vals) * 0.8, 5):
            nums_sorted = sorted(nums)
            p95 = nums_sorted[min(int(len(nums_sorted) * 0.95), len(nums_sorted) - 1)]
            dist_str = f"min={min(nums):.2f}, avg={sum(nums)/len(nums):.2f}, p95={p95:.2f}, max={max(nums):.2f}"
        elif uniq <= max(30, int(n * 0.3)):
            top5 = Counter(col_vals).most_common(5)
            dist_str = ", ".join(f"{_md_escape_cell(k)}({v}/{v/n*100:.1f}%)" for k, v in top5)
        else:
            sample3 = [_md_escape_cell(x)[:20] for x in col_vals[:3]]
            dist_str = f"高基数文本，示例: {', '.join(sample3)}"
        lines.append(f"| `{_md_escape_cell(col_name)}` | {non_null_pct:.1f}% | {uniq} | {dist_str} |")
    return "\n".join(lines)


def _stratified_sample_rows(data_rows: List[List[Any]], limit: int = SAMPLE_ROWS_LARGE_TABLE) -> List[List[Any]]:
    """Select first 20 rows plus evenly spaced rows across the full table."""
    if len(data_rows) <= limit:
        return data_rows
    head = data_rows[:20]
    rest = data_rows[20:]
    need = limit - len(head)
    step = max(len(rest) / need, 1.0)
    sampled = [rest[min(int(i * step), len(rest) - 1)] for i in range(need)]
    return head + sampled


def _rows_to_markdown_table(rows: List[List[Any]]) -> str:
    cleaned_rows = [r for r in rows if any(str(c or "").strip() for c in r)]
    if not cleaned_rows:
        return "_(空表)_"
    max_cols = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
    header = [_md_escape_cell(c) or f"Col{i+1}" for i, c in enumerate(padded[0])]
    data_rows = padded[1:]

    parts: List[str] = []
    if len(data_rows) > LARGE_TABLE_THRESHOLD:
        parts.append(_profile_large_table(header, data_rows))
        display_rows = _stratified_sample_rows(data_rows, SAMPLE_ROWS_LARGE_TABLE)
        parts.append(f"\n### 代表性抽样明细（从全量 {len(data_rows)} 行分层抽取 {len(display_rows)} 行）")
    else:
        display_rows = data_rows

    tbl_lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * max_cols) + " |",
    ]
    for r in display_rows:
        tbl_lines.append("| " + " | ".join(_md_escape_cell(c) for c in r) + " |")
    parts.append("\n".join(tbl_lines))
    return "\n\n".join(parts)


class _CleanHTMLParser(HTMLParser):
    """Pure stdlib HTML-to-Markdown extractor for Feishu/DingTalk/Confluence HTML exports."""

    SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer"}

    def __init__(self) -> None:
        super().__init__()
        self.skip_depth = 0
        self.blocks: List[str] = []
        self.buf: List[str] = []
        self.in_table_row: List[str] = []
        self.in_td = False

    def _flush(self, prefix: str = "") -> None:
        txt = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf.clear()
        if txt:
            self.blocks.append(f"{prefix}{txt}")

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if t in ("h1", "h2", "h3", "p", "div", "li", "blockquote", "br"):
            self._flush()
        if t == "tr":
            self.in_table_row = []
        elif t in ("td", "th"):
            self.in_td = True
            self.buf.clear()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth > 0:
            return
        if t == "h1":
            self._flush("# ")
        elif t == "h2":
            self._flush("## ")
        elif t == "h3":
            self._flush("### ")
        elif t == "li":
            self._flush("- ")
        elif t == "blockquote":
            self._flush("> ")
        elif t in ("td", "th"):
            cell = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            self.buf.clear()
            self.in_table_row.append(cell)
            self.in_td = False
        elif t == "tr":
            if any(self.in_table_row):
                self.blocks.append("| " + " | ".join(_md_escape_cell(c) for c in self.in_table_row) + " |")
            self.in_table_row = []
        elif t in ("p", "div"):
            self._flush()

    def handle_data(self, data: str) -> None:
        if self.skip_depth == 0:
            self.buf.append(data)

    def get_markdown(self) -> str:
        self._flush()
        return "\n\n".join(self.blocks)


def parse_html(path: Path) -> Tuple[str, str]:
    text, enc = read_text_auto(path)
    p = _CleanHTMLParser()
    p.feed(text)
    return p.get_markdown(), f"stdlib_html({enc})"


EMAIL_QUOTE_SPLIT_RE = re.compile(
    r"(?m)^(?:"
    r"-{4,}\s*(?:Original Message|原始邮件|Forwarded message)\s*-{4,}|"
    r"On .+ wrote:\s*$|"
    r"在\s*20\d{2}.+写道[：:]\s*$"
    r")"
)


def parse_eml(path: Path) -> Tuple[str, str]:
    raw_bytes = path.read_bytes()
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    headers = [
        f"# 邮件：{msg.get('subject', '(无主题)')}",
        "",
        f"- **发件人**：{msg.get('from', '')}",
        f"- **收件人**：{msg.get('to', '')}",
        f"- **日期**：{msg.get('date', '')}",
        "",
    ]

    plain_body = ""
    html_body = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_disposition() == "attachment":
                continue
            ctype = part.get_content_type()
            if ctype == "text/plain" and not plain_body:
                try:
                    plain_body = part.get_content()
                except Exception:
                    pass
            elif ctype == "text/html" and not html_body:
                try:
                    html_body = part.get_content()
                except Exception:
                    pass
    else:
        ctype = msg.get_content_type()
        try:
            content = msg.get_content()
        except Exception:
            content = raw_bytes.decode("utf-8", errors="replace")
        if ctype == "text/html":
            html_body = str(content)
        else:
            plain_body = str(content)

    if plain_body:
        body = str(plain_body).replace("\r\n", "\n")
    elif html_body:
        p = _CleanHTMLParser()
        p.feed(str(html_body))
        body = p.get_markdown()
    else:
        body = "_(空邮件正文)_"

    # Strip historical quoted reply chains to eliminate massive duplicate token bloat
    split_m = EMAIL_QUOTE_SPLIT_RE.search(body)
    stripped_reply = False
    if split_m:
        body = body[: split_m.start()].rstrip()
        stripped_reply = True

    cleaned_lines = [ln for ln in body.splitlines() if not ln.lstrip().startswith(">")]
    if len(cleaned_lines) < len(body.splitlines()):
        stripped_reply = True
    body_final = "\n".join(cleaned_lines).strip()
    if stripped_reply:
        body_final += "\n\n> _(已自动剥离邮件历史引用回复链以去除重复噪音)_"

    return "\n".join(headers) + body_final, "stdlib_eml"


WECHAT_HEADER_RE = re.compile(
    r"^(?:\[?)(20\d{2}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+([^\r\n:：]{1,30})[:：]?\s*(.*)$"
)
MEDIA_BURST_RE = re.compile(r"^(?:\[(?:图片|表情|动画表情|语音|视频|文件|链接)\]\s*)+$")


def parse_plain_or_wechat_txt(path: Path) -> Tuple[str, str]:
    text, enc = read_text_auto(path)
    text = text.replace("\r\n", "\n")
    lines = text.splitlines()

    # Auto-detect WeChat / WeCom multi-line chat exports (>= 3 timestamped speaker headers)
    header_hits = sum(1 for ln in lines[:40] if WECHAT_HEADER_RE.match(ln.strip()))
    if header_hits >= 3:
        msgs: List[Tuple[str, str, List[str]]] = []
        for ln in lines:
            s = ln.strip()
            if not s:
                continue
            m = WECHAT_HEADER_RE.match(s)
            if m:
                ts, sender, inline = m.group(1), m.group(2).strip(), m.group(3).strip()
                msgs.append((ts, sender, [inline] if inline else []))
            elif msgs:
                msgs[-1][2].append(s)

        out = [f"# 聊天记录导出：{path.stem}", ""]
        media_skipped = 0
        for ts, sender, body_parts in msgs:
            content = " / ".join(p for p in body_parts if p).strip()
            if not content or MEDIA_BURST_RE.match(content):
                media_skipped += 1
                continue
            if media_skipped > 0:
                out.append(f"- _(已折叠 {media_skipped} 条纯图片/表情/语音占位消息)_")
                media_skipped = 0
            out.append(f"- [{ts}] **{sender}**: {content}")
        if media_skipped > 0:
            out.append(f"- _(已折叠 {media_skipped} 条纯图片/表情/语音占位消息)_")
        return "\n".join(out), f"wechat_chat_txt({enc})"

    return text, f"plain_text({enc})"


def parse_docx(path: Path) -> Tuple[str, str]:
    try:
        import docx  # type: ignore

        doc = docx.Document(str(path))
        parts: List[str] = []
        from docx.oxml.table import CT_Tbl  # type: ignore
        from docx.oxml.text.paragraph import CT_P  # type: ignore
        from docx.table import Table  # type: ignore
        from docx.text.paragraph import Paragraph  # type: ignore

        for child in doc.element.body.iterchildren():
            if isinstance(child, CT_P):
                p = Paragraph(child, doc)
                txt = p.text.strip()
                if not txt:
                    continue
                style_name = (p.style.name or "").lower() if p.style else ""
                if "heading 1" in style_name or "标题 1" in style_name:
                    parts.append(f"# {txt}")
                elif "heading 2" in style_name or "标题 2" in style_name:
                    parts.append(f"## {txt}")
                elif "heading 3" in style_name or "标题 3" in style_name:
                    parts.append(f"### {txt}")
                else:
                    parts.append(txt)
            elif isinstance(child, CT_Tbl):
                tbl = Table(child, doc)
                rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
                parts.append(_rows_to_markdown_table(rows))
        return "\n\n".join(parts), "python-docx"
    except ImportError:
        pass

    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paras: List[str] = []
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            paras.append(line)
    return "\n\n".join(paras), "stdlib_ooxml_docx"


def parse_pptx(path: Path) -> Tuple[str, str]:
    # Some exporters omit package metadata or slide-to-notes relationships.
    # Only infer notes by filename when the entire deck lacks notes relations.
    with zipfile.ZipFile(path) as package:
        names = set(package.namelist())
        if "[Content_Types].xml" not in names:
            return _parse_pptx_xml(path)
        has_notes = any(n.startswith("ppt/notesSlides/notesSlide") for n in names)
        if has_notes and not any(
            b"/notesSlide" in package.read(n)
            for n in names if n.startswith("ppt/slides/_rels/") and n.endswith(".rels")
        ):
            return _parse_pptx_xml(path)
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(str(path))
        slides_md: List[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            lines = [f"## Slide {idx}"]
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for p in shape.text_frame.paragraphs:
                        txt = p.text.strip()
                        if txt:
                            lines.append(txt)
                if shape.has_table:
                    rows = [[c.text.strip() for c in r.cells] for r in shape.table.rows]
                    lines.append(_rows_to_markdown_table(rows))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                note = slide.notes_slide.notes_text_frame.text.strip()
                if note:
                    lines.append(f"\n> **演讲备注**：{note}")
            slides_md.append("\n".join(lines))
        return "\n\n".join(slides_md), "python-pptx"
    except ImportError:
        return _parse_pptx_xml(path)


def _parse_pptx_xml(path: Path) -> Tuple[str, str]:
    slides_md = []
    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()
        slide_files = sorted(
            [n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)],
            key=lambda n: int(re.findall(r"\d+", n)[-1]),
        )
        ns = {
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
        }
        for slide_file in slide_files:
            slide_num = int(re.findall(r"\d+", slide_file)[-1])
            root = ET.fromstring(zf.read(slide_file))
            lines = [f"## Slide {slide_num}"]
            for p_el in root.findall(".//a:p", ns):
                texts = [t.text for t in p_el.findall(".//a:t", ns) if t.text]
                line = "".join(texts).strip()
                if line:
                    lines.append(line)
            notes_file = f"ppt/notesSlides/notesSlide{slide_num}.xml"
            if notes_file in names:
                nroot = ET.fromstring(zf.read(notes_file))
                nlines = []
                for p_el in nroot.findall(".//a:p", ns):
                    t = "".join(x.text for x in p_el.findall(".//a:t", ns) if x.text).strip()
                    if t and not t.isdigit():
                        nlines.append(t)
                if nlines:
                    lines.append(f"\n> **演讲备注**：{' '.join(nlines)}")
            slides_md.append("\n".join(lines))
    return "\n\n".join(slides_md), "stdlib_ooxml_pptx"


def parse_xlsx(path: Path) -> Tuple[str, str]:
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(str(path), data_only=True, read_only=True)
        parts: List[str] = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = [list(row) for row in ws.iter_rows(values_only=True)]
            parts.append(f"## Sheet: {sheet_name}\n\n{_rows_to_markdown_table(rows)}")
        wb.close()
        return "\n\n".join(parts), "openpyxl"
    except ImportError:
        pass

    with zipfile.ZipFile(path, "r") as zf:
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
                txt = "".join(
                    t.text for t in si.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t") if t.text
                )
                shared_strings.append(txt)
        sheet_files = sorted(
            [n for n in zf.namelist() if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)],
            key=lambda n: int(re.findall(r"\d+", n)[-1]),
        )
        parts = []
        ns_uri = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        for idx, sf in enumerate(sheet_files, start=1):
            root = ET.fromstring(zf.read(sf))
            rows: List[List[str]] = []
            for row_el in root.findall(f".//{ns_uri}row"):
                row_vals: List[str] = []
                for c_el in row_el.findall(f"{ns_uri}c"):
                    ctype = c_el.attrib.get("t", "")
                    v_el = c_el.find(f"{ns_uri}v")
                    val = ""
                    if v_el is not None and v_el.text is not None:
                        if ctype == "s":
                            si_idx = int(v_el.text)
                            val = shared_strings[si_idx] if si_idx < len(shared_strings) else ""
                        else:
                            val = v_el.text
                    else:
                        is_el = c_el.find(f"{ns_uri}is")
                        if is_el is not None:
                            val = "".join(t.text for t in is_el.findall(f".//{ns_uri}t") if t.text)
                    row_vals.append(val)
                rows.append(row_vals)
            parts.append(f"## Sheet {idx}\n\n{_rows_to_markdown_table(rows)}")
    return "\n\n".join(parts), "stdlib_ooxml_xlsx"


def parse_pdf(path: Path) -> Tuple[str, str, bool]:
    """Returns (markdown_text, parser_used, needs_ocr)."""
    pypdf_err = ""
    try:
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(str(path))
        pages: List[str] = []
        non_empty_chars = 0
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            non_empty_chars += len(txt)
            pages.append(f"## Page {idx}\n\n{txt if txt else '_(本页无可选文本，疑似扫描图)_'}")
        if non_empty_chars >= 20 or len(reader.pages) == 0:
            return "\n\n".join(pages), "pypdf", False
        pypdf_err = "pypdf extracted <20 chars, trying pymupdf fallback"
    except Exception as exc:
        pypdf_err = str(exc)

    try:
        fitz = load_pymupdf()

        doc = fitz.open(str(path))
        pages = []
        non_empty_chars = 0
        for idx, page in enumerate(doc, start=1):
            txt = page.get_text("text").strip()
            non_empty_chars += len(txt)
            pages.append(f"## Page {idx}\n\n{txt if txt else '_(本页无可选文本，疑似扫描图)_'}")
        page_cnt = len(pages)
        doc.close()
        needs_ocr = non_empty_chars < 20 and page_cnt > 0
        if needs_ocr:
            pages.insert(0, "> [NEEDS_OCR] 该 PDF 提取文本极少，疑似扫描件，请运行 `extract_pdf_pages.py` 挂载 OCR/视觉阶段。")
        return "\n\n".join(pages), "pymupdf", needs_ocr
    except Exception as exc:
        raise RuntimeError(
            f"PDF parsing failed (pypdf: {pypdf_err}; pymupdf: {exc}). Install pypdf or pymupdf."
        ) from exc


def parse_csv_tsv(path: Path, delimiter: str) -> Tuple[str, str]:
    text, enc = read_text_auto(path)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    return _rows_to_markdown_table(rows), f"stdlib_csv({enc})"


def _format_chat_messages(msgs: List[Dict[str, Any]], title: str = "") -> str:
    lines: List[str] = []
    if title:
        lines.append(f"# 会话记录：{title}")
        lines.append("")
    for m in msgs:
        ts = m.get("timestamp") or m.get("time") or m.get("date") or m.get("created_at") or ""
        sender = (
            m.get("sender")
            or m.get("author")
            or m.get("user")
            or m.get("from")
            or m.get("name")
            or "未知成员"
        )
        content = m.get("content") or m.get("text") or m.get("message") or m.get("body") or ""
        if isinstance(content, dict):
            content = json.dumps(content, ensure_ascii=False)
        content_clean = str(content).replace("\r\n", "\n").replace("\n", " / ").strip()
        if not content_clean:
            continue
        ts_prefix = f"[{ts}] " if ts else ""
        lines.append(f"- {ts_prefix}**{sender}**: {content_clean}")
    return "\n".join(lines)


def parse_json_or_chat(path: Path) -> Tuple[str, str]:
    text, enc = read_text_auto(path)
    if path.suffix.lower() == ".jsonl":
        records = [json.loads(line) for line in text.splitlines() if line.strip()]
        if records and isinstance(records[0], dict) and any(
            k in records[0] for k in ("sender", "author", "user", "message", "content", "text")
        ):
            return _format_chat_messages(records, title=path.stem), f"chat_jsonl({enc})"
        return "```json\n" + json.dumps(records, ensure_ascii=False, indent=2) + "\n```", f"jsonl({enc})"

    data = json.loads(text)
    if isinstance(data, dict):
        msgs = data.get("messages") or data.get("records") or data.get("chat_logs")
        if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict):
            title = str(data.get("channel") or data.get("group_name") or data.get("title") or path.stem)
            header_meta = []
            for k in ("platform", "channel", "group_name", "exported_at", "participants"):
                if k in data:
                    header_meta.append(f"- **{k}**: {data[k]}")
            body = _format_chat_messages(msgs, title=title)
            if header_meta:
                return "\n".join(header_meta) + "\n\n" + body, f"chat_json({enc})"
            return body, f"chat_json({enc})"
    if isinstance(data, list) and data and isinstance(data[0], dict) and any(
        k in data[0] for k in ("sender", "author", "user", "message", "content", "text")
    ):
        return _format_chat_messages(data, title=path.stem), f"chat_json_list({enc})"

    return "```json\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n```", f"json({enc})"


def normalize_one(src: Dict[str, Any]) -> Tuple[str, str, bool]:
    fpath = Path(src["absolute_path"])
    ext = src["extension"].lower()
    if ext == ".docx":
        t, p = parse_docx(fpath)
        return t, p, False
    if ext == ".pptx":
        t, p = parse_pptx(fpath)
        return t, p, False
    if ext == ".xlsx":
        t, p = parse_xlsx(fpath)
        return t, p, False
    if ext == ".pdf":
        return parse_pdf(fpath)
    if ext == ".csv":
        t, p = parse_csv_tsv(fpath, ",")
        return t, p, False
    if ext == ".tsv":
        t, p = parse_csv_tsv(fpath, "\t")
        return t, p, False
    if ext in (".json", ".jsonl"):
        t, p = parse_json_or_chat(fpath)
        return t, p, False
    if ext == ".eml":
        t, p = parse_eml(fpath)
        return t, p, False
    if ext in (".html", ".htm"):
        t, p = parse_html(fpath)
        return t, p, False
    t, p = parse_plain_or_wechat_txt(fpath)
    return t, p, False


def normalize_workspace(workspace_dir: Path, incremental: bool = False) -> Dict[str, Any]:
    staging_dir = workspace_dir / "staging"
    norm_dir = staging_dir / "normalized"
    norm_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = staging_dir / "source_manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"[ERROR] Missing {manifest_path}. Run intake_profiler.py first.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failed_sources: List[Dict[str, Any]] = []
    ocr_needed_sources: List[str] = []
    processed_count = 0

    for src in manifest.get("sources", []):
        if src.get("status") != "active":
            continue
        if incremental and not src.get("is_new_batch", True) and src.get("normalized_path") and not src.get("normalize_error"):
            continue
        try:
            body_text, parser_used, needs_ocr = normalize_one(src)
            body_text = body_text.strip()
            stem_safe = safe_filename(Path(src["filename"]).stem)
            out_name = f"{src['source_id']}_{stem_safe}.md"
            out_path = norm_dir / out_name

            sh = simhash64(body_text)
            meta = {
                "source_id": src["source_id"],
                "original_path": src["relative_path"],
                "source_sha256": src["source_sha256"],
                "parser": parser_used,
                "version_role": src.get("version_role", "standalone"),
                "superseded_by": src.get("superseded_by"),
                "needs_ocr": needs_ocr,
                "mtime_utc": src.get("mtime_utc"),
            }
            full_doc = dump_yaml_frontmatter(meta) + "\n" + body_text + "\n"
            out_path.write_text(full_doc, encoding="utf-8")

            src.pop("normalize_error", None)
            src["parser"] = parser_used
            src["needs_ocr"] = needs_ocr
            src["normalized_path"] = f"normalized/{out_name}"
            src["normalized_sha256"] = sha256_file(out_path)
            src["line_count"] = len(full_doc.splitlines())
            src["char_count"] = len(body_text)
            src["simhash64"] = f"{sh:016x}"
            if needs_ocr:
                ocr_needed_sources.append(src["source_id"])
            processed_count += 1
        except Exception as exc:
            failed_sources.append(
                {
                    "source_id": src["source_id"],
                    "relative_path": src["relative_path"],
                    "error": str(exc),
                }
            )
            src["normalize_error"] = str(exc)

    active_norm = [s for s in manifest.get("sources", []) if s.get("simhash64") and s.get("char_count", 0) >= 80]
    near_duplicates: List[Dict[str, Any]] = []
    for i in range(len(active_norm)):
        for j in range(i + 1, len(active_norm)):
            a, b = active_norm[i], active_norm[j]
            dist = hamming_distance(int(a["simhash64"], 16), int(b["simhash64"], 16))
            if dist <= 6:
                near_duplicates.append(
                    {
                        "source_a": a["source_id"],
                        "path_a": a["relative_path"],
                        "source_b": b["source_id"],
                        "path_b": b["relative_path"],
                        "hamming_distance": dist,
                    }
                )

    manifest["near_duplicates"] = near_duplicates
    manifest["failed_normalizations"] = failed_sources
    manifest["ocr_needed_sources"] = [
        s["source_id"] for s in manifest["sources"] if s.get("status") == "active" and s.get("needs_ocr")
    ]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    report = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "processed_count": processed_count,
        "failed_count": len(failed_sources),
        "ocr_needed_count": len(ocr_needed_sources),
        "near_duplicates_detected": len(near_duplicates),
        "failed_sources": failed_sources,
        "ocr_needed_sources": ocr_needed_sources,
        "near_duplicates": near_duplicates,
    }
    (staging_dir / "normalize_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Normalize multi-format sources to canonical Markdown.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--incremental", action="store_true", help="Only process new batch sources")
    args = parser.parse_args()

    report = normalize_workspace(Path(args.workspace), incremental=args.incremental)
    print(
        f"[OK] Normalization complete: Processed={report['processed_count']} "
        f"| Failed={report['failed_count']} | NeedsOCR={report['ocr_needed_count']} "
        f"| NearDuplicates={report['near_duplicates_detected']}"
    )
    for err in report["failed_sources"]:
        print(f"  [WARN] {err['source_id']} ({err['relative_path']}): {err['error']}")


if __name__ == "__main__":
    main()
