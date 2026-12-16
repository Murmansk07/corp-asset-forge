#!/usr/bin/env python3
"""Sprint 3 Stage Tool: Render scanned PDFs (needs_ocr=True) to PNG pages and splice OCR text back."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from common import (
    dump_yaml_frontmatter,
    ensure_utf8_stdio,
    load_pymupdf,
    parse_frontmatter,
    read_text_auto,
    sha256_file,
    simhash64,
)


def render_ocr_pages(
    workspace_dir: Path,
    source_id: Optional[str] = None,
    dpi: int = 150,
    max_pages: int = 30,
) -> Dict[str, Any]:
    try:
        fitz = load_pymupdf()
    except ImportError as exc:
        raise SystemExit("[ERROR] pymupdf (fitz) is required to render PDF pages. Install: pip install pymupdf") from exc

    staging_dir = workspace_dir / "staging"
    manifest_path = staging_dir / "source_manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"[ERROR] Missing {manifest_path}. Run intake_profiler.py and normalize_sources.py first.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    targets = [
        s
        for s in manifest.get("sources", [])
        if s.get("status") == "active"
        and s.get("extension", "").lower() == ".pdf"
        and ((source_id and s["source_id"] == source_id) or (not source_id and s.get("needs_ocr")))
    ]

    ocr_root = staging_dir / "ocr_pages"
    ocr_root.mkdir(parents=True, exist_ok=True)
    queue: List[Dict[str, Any]] = []

    for src in targets:
        sid = src["source_id"]
        pdf_path = Path(src["absolute_path"])
        if not pdf_path.exists():
            continue
        out_dir = ocr_root / sid
        out_dir.mkdir(parents=True, exist_ok=True)

        doc = fitz.open(str(pdf_path))
        page_paths: List[str] = []
        limit = min(len(doc), max_pages)
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        for idx in range(limit):
            pix = doc[idx].get_pixmap(matrix=mat)
            img_path = out_dir / f"page_{idx + 1:03d}.png"
            pix.save(str(img_path))
            page_paths.append(img_path.relative_to(staging_dir).as_posix())
        total_pages = len(doc)
        doc.close()

        queue.append(
            {
                "source_id": sid,
                "original_path": src["relative_path"],
                "normalized_path": src.get("normalized_path"),
                "total_pages": total_pages,
                "rendered_pages": len(page_paths),
                "page_images": page_paths,
            }
        )

    report = {
        "schema": "ocr-queue/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dpi": dpi,
        "sources_rendered": len(queue),
        "queue": queue,
    }
    (ocr_root / "ocr_queue.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def apply_ocr_text(workspace_dir: Path, source_id: str, ocr_text: str, ocr_engine: str = "vision_ocr") -> Path:
    """Splice OCR/vision-transcribed Markdown cleanly back into staging/normalized/<SRC_ID>_*.md."""
    staging_dir = workspace_dir / "staging"
    manifest_path = staging_dir / "source_manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"[ERROR] Missing {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    target_src = next((s for s in manifest.get("sources", []) if s.get("source_id") == source_id), None)
    if target_src is None or not target_src.get("normalized_path"):
        raise SystemExit(f"[ERROR] Source '{source_id}' not found or not yet normalized.")

    norm_path = staging_dir / target_src["normalized_path"]
    meta, _ = parse_frontmatter(norm_path.read_text(encoding="utf-8"))
    clean_body = ocr_text.replace("\r\n", "\n").strip()

    meta["parser"] = f"{meta.get('parser', 'pdf')}+{ocr_engine}"
    meta["needs_ocr"] = False
    meta["ocr_completed_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    full_doc = dump_yaml_frontmatter(meta) + "\n" + clean_body + "\n"
    norm_path.write_text(full_doc, encoding="utf-8")

    target_src["parser"] = meta["parser"]
    target_src["needs_ocr"] = False
    target_src["normalized_sha256"] = sha256_file(norm_path)
    target_src["line_count"] = len(full_doc.splitlines())
    target_src["char_count"] = len(clean_body)
    target_src["simhash64"] = f"{simhash64(clean_body):016x}"
    manifest["ocr_needed_sources"] = [
        sid for sid in (manifest.get("ocr_needed_sources") or []) if sid != source_id
    ]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return norm_path


def main() -> None:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Render scanned PDFs to PNG for OCR/vision and apply transcribed text.")
    parser.add_argument("--workspace", required=True, help="Path to precipitation workspace")
    parser.add_argument("--source-id", default=None, help="Target specific SRC-xxx (defaults to all needs_ocr=True)")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--max-pages", type=int, default=30)
    parser.add_argument("--apply-ocr", default=None, help="Source ID to write OCR text back into (e.g., SRC-009)")
    parser.add_argument("--text-file", default=None, help="Markdown/text file containing OCR result for --apply-ocr")
    parser.add_argument("--ocr-engine", default="vision_ocr")
    args = parser.parse_args()

    ws = Path(args.workspace)
    if args.apply_ocr:
        if not args.text_file:
            raise SystemExit("[ERROR] --text-file is required with --apply-ocr")
        txt, _ = read_text_auto(Path(args.text_file))
        out = apply_ocr_text(ws, args.apply_ocr, txt, ocr_engine=args.ocr_engine)
        print(f"[OK] OCR text spliced into {out}. Re-run pii_scanner.py to refresh staging/sanitized/.")
        return

    rep = render_ocr_pages(ws, source_id=args.source_id, dpi=args.dpi, max_pages=args.max_pages)
    print(
        f"[OK] Rendered {rep['sources_rendered']} scanned PDF(s) -> {ws / 'staging' / 'ocr_pages' / 'ocr_queue.json'}"
    )
    for item in rep["queue"]:
        print(f"  - {item['source_id']} ({item['original_path']}): {item['rendered_pages']}/{item['total_pages']} pages")


if __name__ == "__main__":
    main()
