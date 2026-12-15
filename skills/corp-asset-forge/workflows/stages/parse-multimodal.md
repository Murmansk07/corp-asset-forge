# Supporting Stage: Multimodal / Scanned PDF OCR

**Trigger condition**: Only load this stage when `normalize_sources.py` reports `NeedsOCR > 0` (or the user explicitly requests extracting scanned image-only PDFs). Never treat this stage as a standalone top-level route.

## Procedure

1. Render scanned PDF pages to PNG images under `<workspace>/staging/ocr_pages/`:
   ```bash
   python "${SKILL_DIR}/scripts/extract_pdf_pages.py" --workspace "<workspace>" --dpi 150
   ```
2. Read `<workspace>/staging/ocr_pages/ocr_queue.json` to get the list of rendered `page_NNN.png` files per `source_id`.
3. Transcribe each page faithfully (using the host Agent's native vision `read_file` or an approved local OCR engine) into a clean Markdown file `<workspace>/staging/ocr_pages/<SRC_ID>_ocr.md` organized by `## Page N`, preserving exact wording, numbers, and tables without summarizing.
4. Splice the transcribed text back into `staging/normalized/` and refresh sanitized copies:
   ```bash
   python "${SKILL_DIR}/scripts/extract_pdf_pages.py" --workspace "<workspace>" --apply-ocr "<SRC_ID>" --text-file "<workspace>/staging/ocr_pages/<SRC_ID>_ocr.md"
   python "${SKILL_DIR}/scripts/pii_scanner.py" --workspace "<workspace>"
   ```
5. Return directly to the active top-level route's next step.
