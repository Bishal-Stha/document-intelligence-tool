# Document Intelligence Tool

Invoice extraction pipeline with embedded PDF text reading, a pluggable OCR hook, arithmetic and date validation, per-field confidence scoring, and a React human-review UI.

## Status

Synthetic dataset ready (24 PDFs across `standard`, `compact`, and `boxed` layouts + `samples/ground_truth.json`). Four tricky invoices cover arithmetic mismatches, invalid dates, garbled OCR-like text, and missing tax lines.

Regenerate samples anytime:

```bash
python scripts/generate_invoices.py
```

Building next:
- Extraction, validation, and calibrated confidence scoring pipeline
- FastAPI service with privacy-first temp upload cleanup
- Evaluation script, pytest suite, and CI workflow
- Human-review React + Vite UI with inline edits and JSON/CSV export

## Quick start (coming up)

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```
