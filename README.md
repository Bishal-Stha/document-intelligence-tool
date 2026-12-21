# Document Intelligence Tool

**Live demo:** https://document-intelligence-tool.vercel.app

A lightweight invoice extraction tool with validation rules, per-field confidence scoring, an evaluation script, and a React UI for human review.

It reads embedded PDF text directly with `pypdf`, includes a pluggable Tesseract OCR hook for PNG/JPG scans, flags suspicious fields instead of guessing quietly, and lets a reviewer fix values inline before exporting clean JSON or CSV.

## Privacy note

Uploaded files are written to a temporary file only for the duration of the request and **deleted immediately in a `finally` block** after extraction (whether extraction succeeds or fails). The API confirms cleanup via the `X-Temp-Deleted: true` response header. All sample PDFs in `samples/` are 100% synthetic with invented vendor and customer names — no real invoices or PII are included.

## What's inside

- `scripts/generate_invoices.py` — generates 24 synthetic PDF invoices across 3 layout templates (`standard`, `compact`, `boxed`) plus `samples/ground_truth.json` (20 clean, 4 intentionally tricky).
- `app/ocr.py` — validates upload type, size, and magic bytes; extracts embedded PDF text with line layout; calls Tesseract CLI if installed for PNG/JPG images (otherwise returns a clear `503` message).
- `app/extract.py` — regex and layout-aware extractors for `invoice_number`, `invoice_date`, `vendor_name`, `subtotal`, `tax`, `total`, and `line_items`.
- `app/validate.py` — checks required fields, calendar date sanity, line-item math (`qty * unit_price == amount`), `subtotal == sum(line_items)` (±0.02), and `subtotal + tax == total` (±0.02).
- `app/confidence.py` — computes per-field confidence (`0.0–1.0`) from pattern strength, fallback/OCR penalties, and validation outcomes (failing arithmetic or invalid dates cap confidence and set `needs_review = true`).
- `app/main.py` — FastAPI endpoints: `GET /health`, `GET /samples`, `POST /samples/{id}/extract`, `POST /extract`, and `POST /export/csv`.
- `eval/run_eval.py` — scores all 24 invoices against ground truth and checks confidence calibration; saves `eval/results.json` and `eval/results.txt`.
- `frontend/` — React + Vite review UI with upload dropzone, sample picker, color-coded confidence badges, inline editing, live arithmetic re-check, and JSON/CSV export.
- `tests/` — pytest suite covering extraction, tricky cases, validation, OCR fallback, temp-file cleanup, CSV export safety, and eval calibration.

## Measured results (synthetic benchmark)

Measured with `python eval/run_eval.py` across 24 synthetic PDFs (20 clean, 4 tricky):

| Field | All (n=24) | Clean (n=20) | Tricky (n=4) |
| --- | ---: | ---: | ---: |
| `invoice_number` | 95.8% (23/24) | 100.0% | 75.0% |
| `invoice_date` | 95.8% (23/24) | 100.0% | 75.0% |
| `vendor_name` | 100.0% (24/24) | 100.0% | 100.0% |
| `subtotal` | 100.0% (24/24) | 100.0% | 100.0% |
| `tax` | 95.8% (23/24) | 100.0% | 75.0% |
| `total` | 95.8% (23/24) | 100.0% | 75.0% |
| `line_items` | 100.0% (24/24) | 100.0% | 100.0% |

**Review routing:** 4/4 tricky invoices flagged for review (100.0%), 0/20 clean invoices falsely flagged (0.0%).

**Confidence calibration:**

| Metric | Value |
| --- | ---: |
| Mean confidence — correct fields (`n=164`) | `0.9413` |
| Mean confidence — incorrect fields (`n=4`) | `0.1525` |
| Gap (correct − incorrect) | `+0.7888` |
| Brier score (lower is better) | `0.0109` |
| Ordering check (`correct > incorrect`) | **PASS** |

### Honest failure & flagged examples

- `inv_21` (`standard`, arithmetic mismatch): extracted printed total `$2,353.27`, caught `subtotal + tax = $2,334.77` (`total_mismatch`), capped total confidence and flagged for review.
- `inv_22` (`compact`, subtotal mismatch): extracted printed subtotal `$4,304.26`, caught line-item sum `$4,329.26` (`subtotal_mismatch` and cascading `total_mismatch`), flagged for review.
- `inv_23` (`boxed`, corrupted text & bad date): garbled `Ref No: ???-##81` returned `None` (`conf=0.180`); impossible date `2025-13-42` flagged `invalid_date` (`conf=0.250`).
- `inv_24` (`standard`, missing tax & OCR-style noise): tax line omitted (`None`, `conf=0.000`); degraded total `$l,336.O3` returned `None` (`conf=0.180`).

### Honest limitations

- **Synthetic dataset:** High clean accuracy reflects three known generated PDF templates. Real-world vendor invoices vary widely (multi-page tables, handwritten notes, discounts, currencies) and will need extra patterns or an OCR/VLM stage.
- **Optional Tesseract:** Tesseract is not required to run the API, tests, or UI on embedded-text PDFs. Uploading PNG/JPG images or image-only scanned PDFs requires installing `tesseract-ocr` on the host (and optionally setting `TESSERACT_CMD`). Without it, image requests return a clear `503` response.

## Quick start

### Backend & evaluation

```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Run tests and evaluation:

```bash
pytest --cov=app --cov-report=term-missing
python eval/run_eval.py
```

Regenerate synthetic invoices:

```bash
python scripts/generate_invoices.py
```

### Frontend (human-review UI)

```bash
cd frontend
pnpm install
pnpm run dev
```

Vite proxies `/api` to `http://127.0.0.1:8000` by default. Set `VITE_API_URL` if your API runs elsewhere.

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Service status, sample count, upload limit, Tesseract availability |
| `GET` | `/samples` | List the 24 synthetic invoices (`clean` / `tricky`, layout tag) |
| `POST` | `/samples/{id}/extract` | Run extraction + validation on a built-in sample |
| `POST` | `/extract` | Upload a PDF/PNG/JPG, extract fields, delete temp file immediately |
| `POST` | `/export/csv` | Export reviewed invoice fields, line items, and alerts as CSV |
