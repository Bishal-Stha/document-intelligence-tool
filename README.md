# Document Intelligence Tool

Invoice extraction pipeline with embedded PDF text reading, a pluggable OCR hook, arithmetic and date validation, per-field confidence scoring, and a React human-review UI.

## Status

Project scaffold initialized. Building next:
- Synthetic invoice generator (24 PDFs across 3 layouts + ground truth)
- Extraction, validation, and calibrated confidence scoring pipeline
- FastAPI service with privacy-first temp upload cleanup
- Evaluation script, pytest suite, and CI workflow
- Human-review React + Vite UI with inline edits and JSON/CSV export

## Quick start (coming up)

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```
