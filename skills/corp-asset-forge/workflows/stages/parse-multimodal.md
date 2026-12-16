# Supporting Stage: Multimodal / Scanned PDF OCR

**Trigger condition**: Only load this stage when `normalize_sources.py` reports `NeedsOCR > 0` (or the user explicitly requests extracting scanned image-only PDFs). Never treat this stage as a standalone top-level route.

## Procedure

1. **Proactively Ask Model / OCR Choice (`⛔ BLOCKING`)**: Before transcribing scanned PDFs, present the `NeedsOCR` file count and ask the user to choose:
   - **A. Host Vision Model** (use the current Agent's built-in vision model to read rendered PNGs);
   - **B. User-Specified Vision/OCR Model** (user names a preferred model/provider);
   - **C. Local Offline OCR Engine** (e.g., PaddleOCR / Tesseract, zero external upload);
   - **D. Skip Scanned PDFs** (record each approved skip in `discard_ledger.jsonl` with `source_id`, category `manual_exclusion` and a reason).
2. Render scanned PDF pages to PNG images under `<workspace>/staging/ocr_pages/`:
   ```bash
   python "${SKILL_DIR}/scripts/extract_pdf_pages.py" --workspace "<workspace>" --dpi 150
   ```
3. Read `<workspace>/staging/ocr_pages/ocr_queue.json` to get the rendered `page_NNN.png` list per `source_id`.
4. Transcribe each page faithfully using the **user-chosen model/engine** into `<workspace>/staging/ocr_pages/<SRC_ID>_ocr.md` organized by `## Page N`, preserving exact wording, numbers, and tables without summarizing.
5. Splice the transcribed text back into `staging/normalized/` and refresh sanitized copies using the locked `dlp_mode`:
   ```bash
   python "${SKILL_DIR}/scripts/extract_pdf_pages.py" --workspace "<workspace>" --apply-ocr "<SRC_ID>" --text-file "<workspace>/staging/ocr_pages/<SRC_ID>_ocr.md"
   python "${SKILL_DIR}/scripts/pii_scanner.py" --workspace "<workspace>" --dlp-mode "<locked_dlp_mode>"
   ```
6. Return directly to the active top-level route's next step.
