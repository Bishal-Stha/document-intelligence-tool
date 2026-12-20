"""Generate 24 synthetic invoice PDFs across 3 layout templates plus ground truth.

All vendor names, customer names, addresses, invoice numbers, and amounts are
100% invented for testing and benchmarking.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from fpdf import FPDF

ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT / "samples"
PDF_DIR = SAMPLES_DIR / "pdfs"
GROUND_TRUTH_PATH = SAMPLES_DIR / "ground_truth.json"

VENDORS = [
    ("Alderbrook Cloud Systems", "412 Cedar Ridge Rd, Portland, OR 97205"),
    ("Bramble & Pine Logistics", "88 Harborview Ave, Seattle, WA 98101"),
    ("Copperline Design Studio", "190 Market St Suite 400, Denver, CO 80202"),
    ("Driftwood Analytics LLC", "775 Oakwood Blvd, Austin, TX 78701"),
    ("Evergreen Supply Co.", "204 Pine St, Burlington, VT 05401"),
    ("Fieldstone IT Services", "530 Elmwood Terrace, Madison, WI 53703"),
    ("Granite Peak Printing", "118 Summit Way, Salt Lake City, UT 84101"),
    ("Harborlight Security Inc.", "642 Beacon Row, Boston, MA 02108"),
    ("Ironbark Software Labs", "910 Innovation Dr, Raleigh, NC 27601"),
    ("Juniper Field Advisory", "305 Mesa Ln, Santa Fe, NM 87501"),
]

CUSTOMERS = [
    "Northstar Bakery Group",
    "Meadowlark Dental Clinic",
    "Redwood Civic Library",
    "Riverbend Hardware LLC",
    "Solstice Fitness Studio",
    "Maple Leaf Veterinary",
    "Clearwater Engineering",
    "Thistle & Rye Bistro",
]

ITEM_CATALOG = [
    ("Cloud Hosting Tier B", 45.00, 180.00),
    ("API Gateway Usage", 30.00, 120.00),
    ("Frontend Support Retainer", 150.00, 450.00),
    ("Security Audit Review", 200.00, 600.00),
    ("Print Brochure Pack (500)", 65.00, 140.00),
    ("Warehouse Pallet Handling", 55.00, 130.00),
    ("Database Backup Storage", 25.00, 95.00),
    ("UX Wireframe Sprint", 220.00, 520.00),
    ("Hardware Sensor Kit", 80.00, 210.00),
    ("Analytics Dashboard Setup", 175.00, 480.00),
    ("Managed DNS Service", 18.00, 60.00),
    ("Compliance Training Seat", 40.00, 110.00),
]

TAX_RATES = [0.0, 0.05, 0.075, 0.08, 0.0825, 0.10]
LAYOUTS = ["standard", "compact", "boxed"]


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _format_date(year: int, month: int, day: int, idx: int) -> tuple[str, str]:
    """Return (printed_text, canonical_iso_date)."""
    iso = f"{year:04d}-{month:02d}-{day:02d}"
    month_names = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ]
    style = idx % 3
    if style == 0:
        return iso, iso
    if style == 1:
        return f"{month:02d}/{day:02d}/{year:04d}", iso
    return f"{month_names[month - 1]} {day:02d}, {year:04d}", iso


def _build_invoice_data(rng: random.Random, idx: int) -> dict[str, Any]:
    vendor_name, vendor_addr = VENDORS[idx % len(VENDORS)]
    customer = CUSTOMERS[idx % len(CUSTOMERS)]
    layout = LAYOUTS[idx % len(LAYOUTS)]
    year = 2025 if idx < 18 else 2026
    month = (idx % 12) + 1
    day = ((idx * 3) % 27) + 1
    printed_date, iso_date = _format_date(year, month, day, idx)

    prefix = ["INV", "AB", "BR", "CL", "DW"][idx % 5]
    invoice_number = f"{prefix}-{year}-{1040 + idx * 7}"

    num_items = rng.randint(2, 4)
    chosen = rng.sample(ITEM_CATALOG, num_items)
    line_items = []
    for desc, lo, hi in chosen:
        qty = rng.randint(1, 5)
        unit_price = round(rng.uniform(lo, hi), 2)
        amount = round(qty * unit_price, 2)
        line_items.append(
            {
                "description": desc,
                "quantity": qty,
                "unit_price": unit_price,
                "amount": amount,
            }
        )

    subtotal = round(sum(item["amount"] for item in line_items), 2)
    tax_rate = TAX_RATES[idx % len(TAX_RATES)]
    tax = round(subtotal * tax_rate, 2)
    total = round(subtotal + tax, 2)

    record: dict[str, Any] = {
        "id": f"inv_{idx + 1:02d}",
        "filename": f"inv_{idx + 1:02d}.pdf",
        "layout": layout,
        "category": "clean",
        "tricky_reason": None,
        "expected_issues": [],
        "vendor_name": vendor_name,
        "vendor_address": vendor_addr,
        "customer_name": customer,
        "invoice_number": invoice_number,
        "invoice_date": iso_date,
        "printed_date": printed_date,
        "tax_rate": tax_rate,
        "line_items": line_items,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        # Values actually rendered onto the PDF (differ only on tricky cases)
        "render": {
            "invoice_number": invoice_number,
            "date": printed_date,
            "subtotal": subtotal,
            "tax": tax,
            "total": total,
            "omit_tax": False,
            "garbled_total_text": None,
        },
    }
    return record


def _apply_tricky_cases(invoices: list[dict[str, Any]]) -> None:
    """Turn the last 4 invoices into realistic tricky/noisy test cases."""
    # inv_21 (index 20): standard layout, printed total disagrees with subtotal + tax
    inv21 = invoices[20]
    inv21["layout"] = "standard"
    inv21["category"] = "tricky"
    inv21["tricky_reason"] = "arithmetic_total_mismatch"
    inv21["expected_issues"] = ["total_mismatch"]
    wrong_total = round(inv21["subtotal"] + inv21["tax"] + 18.50, 2)
    inv21["total"] = wrong_total
    inv21["render"]["total"] = wrong_total

    # inv_22 (index 21): compact layout, printed subtotal disagrees with line items
    inv22 = invoices[21]
    inv22["layout"] = "compact"
    inv22["category"] = "tricky"
    inv22["tricky_reason"] = "subtotal_mismatch"
    inv22["expected_issues"] = ["subtotal_mismatch", "total_mismatch"]
    wrong_sub = round(max(10.0, inv22["subtotal"] - 25.00), 2)
    inv22["subtotal"] = wrong_sub
    inv22["render"]["subtotal"] = wrong_sub

    # inv_23 (index 22): boxed layout, garbled invoice number and invalid calendar date
    inv23 = invoices[22]
    inv23["layout"] = "boxed"
    inv23["category"] = "tricky"
    inv23["tricky_reason"] = "garbled_number_and_invalid_date"
    inv23["expected_issues"] = ["invalid_date", "missing_required"]
    inv23["render"]["invoice_number"] = "???-##81"
    inv23["render"]["date"] = "2025-13-42"

    # inv_24 (index 23): standard layout, missing tax line and OCR-garbled total
    inv24 = invoices[23]
    inv24["layout"] = "standard"
    inv24["category"] = "tricky"
    inv24["tricky_reason"] = "missing_tax_and_garbled_total"
    inv24["expected_issues"] = ["missing_required"]
    if inv24["tax"] == 0.0:
        inv24["tax"] = round(inv24["subtotal"] * 0.08, 2)
        inv24["total"] = round(inv24["subtotal"] + inv24["tax"], 2)
    inv24["render"]["omit_tax"] = True
    # Substitute digits with lookalike OCR noise so parser cannot cleanly read it
    noisy = (
        f"${inv24['total']:,.2f}"
        .replace("0", "O")
        .replace("1", "l")
        .replace("5", "S")
    )
    inv24["render"]["garbled_total_text"] = noisy


def _render_standard(inv: dict[str, Any], out_path: Path) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(120, 10, inv["vendor_name"])
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(40, 60, 90)
    pdf.cell(0, 10, "INVOICE", align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_text_color(60, 60, 60)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, inv["vendor_address"], new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(100, 6, f"Bill To: {inv['customer_name']}")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Invoice Number: {inv['render']['invoice_number']}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(100, 6, "")
    pdf.cell(0, 6, f"Invoice Date: {inv['render']['date']}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)

    # Table header
    pdf.set_fill_color(235, 240, 246)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(95, 8, "Description", fill=True)
    pdf.cell(20, 8, "Qty", fill=True, align="R")
    pdf.cell(35, 8, "Unit Price", fill=True, align="R")
    pdf.cell(40, 8, "Amount", fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    for item in inv["line_items"]:
        pdf.cell(95, 8, item["description"])
        pdf.cell(20, 8, str(item["quantity"]), align="R")
        pdf.cell(35, 8, _money(item["unit_price"]), align="R")
        pdf.cell(40, 8, _money(item["amount"]), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(4)

    pdf.set_font("Helvetica", "", 10)
    pdf.cell(150, 7, "Subtotal:", align="R")
    pdf.cell(40, 7, _money(inv["render"]["subtotal"]), align="R", new_x="LMARGIN", new_y="NEXT")

    if not inv["render"]["omit_tax"]:
        pct = f"{inv['tax_rate'] * 100:.2f}".rstrip("0").rstrip(".")
        pdf.cell(150, 7, f"Tax ({pct}%):", align="R")
        pdf.cell(40, 7, _money(inv["render"]["tax"]), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 12)
    total_str = inv["render"]["garbled_total_text"] or _money(inv["render"]["total"])
    total_label = "T0ta1:" if inv["render"]["garbled_total_text"] else "Total Due:"
    pdf.cell(150, 9, total_label, align="R")
    pdf.cell(40, 9, total_str, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(10)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 6, "Synthetic sample invoice - payment terms Net 30.", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(out_path))


def _render_compact(inv: dict[str, Any], out_path: Path) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, inv["vendor_name"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 5, f"{inv['vendor_address']} | billing@example.invalid", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(0, 6, f"Inv #: {inv['render']['invoice_number']}    Issued: {inv['render']['date']}    Customer: {inv['customer_name']}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(100, 6, "Item")
    pdf.cell(20, 6, "Qty", align="R")
    pdf.cell(35, 6, "Rate", align="R")
    pdf.cell(35, 6, "Line Total", align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    for item in inv["line_items"]:
        pdf.cell(100, 6, item["description"])
        pdf.cell(20, 6, str(item["quantity"]), align="R")
        pdf.cell(35, 6, _money(item["unit_price"]), align="R")
        pdf.cell(35, 6, _money(item["amount"]), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(2)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(3)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(0, 6, f"Net Subtotal: {_money(inv['render']['subtotal'])}", align="R", new_x="LMARGIN", new_y="NEXT")
    if not inv["render"]["omit_tax"]:
        pdf.cell(0, 6, f"Sales Tax: {_money(inv['render']['tax'])}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 11)
    total_str = inv["render"]["garbled_total_text"] or _money(inv["render"]["total"])
    pdf.cell(0, 7, f"Amount Due: {total_str}", align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(out_path))


def _render_boxed(inv: dict[str, Any], out_path: Path) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Top boxed header
    pdf.set_draw_color(120, 130, 145)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(110, 10, f"VENDOR: {inv['vendor_name']}", border=1)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(80, 10, "TAX INVOICE", border=1, align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9)
    pdf.cell(110, 8, inv["vendor_address"], border=1)
    pdf.cell(80, 8, f"Ref No: {inv['render']['invoice_number']}", border=1, new_x="LMARGIN", new_y="NEXT")

    pdf.cell(110, 8, f"CLIENT: {inv['customer_name']}", border=1)
    pdf.cell(80, 8, f"Date: {inv['render']['date']}", border=1, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    # Grid table
    pdf.set_fill_color(242, 244, 247)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(95, 8, "Service Description", border=1, fill=True)
    pdf.cell(20, 8, "Units", border=1, fill=True, align="C")
    pdf.cell(35, 8, "Price", border=1, fill=True, align="R")
    pdf.cell(40, 8, "Total", border=1, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 9.5)
    for item in inv["line_items"]:
        pdf.cell(95, 8, item["description"], border=1)
        pdf.cell(20, 8, str(item["quantity"]), border=1, align="C")
        pdf.cell(35, 8, _money(item["unit_price"]), border=1, align="R")
        pdf.cell(40, 8, _money(item["amount"]), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(115, 7, "")
    pdf.cell(35, 7, "Sub-Total:", border=1, align="R")
    pdf.cell(40, 7, _money(inv["render"]["subtotal"]), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    if not inv["render"]["omit_tax"]:
        pdf.cell(115, 7, "")
        pdf.cell(35, 7, "VAT/Tax:", border=1, align="R")
        pdf.cell(40, 7, _money(inv["render"]["tax"]), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "B", 11)
    total_str = inv["render"]["garbled_total_text"] or _money(inv["render"]["total"])
    pdf.cell(115, 9, "")
    pdf.cell(35, 9, "Grand Total:", border=1, fill=True, align="R")
    pdf.cell(40, 9, total_str, border=1, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(out_path))


RENDERERS = {
    "standard": _render_standard,
    "compact": _render_compact,
    "boxed": _render_boxed,
}


def generate_all(seed: int = 2026) -> list[dict[str, Any]]:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    invoices = [_build_invoice_data(rng, i) for i in range(24)]
    _apply_tricky_cases(invoices)

    ground_truth: list[dict[str, Any]] = []
    for inv in invoices:
        out_path = PDF_DIR / inv["filename"]
        RENDERERS[inv["layout"]](inv, out_path)
        ground_truth.append(
            {
                "id": inv["id"],
                "filename": inv["filename"],
                "layout": inv["layout"],
                "category": inv["category"],
                "tricky_reason": inv["tricky_reason"],
                "expected_issues": inv["expected_issues"],
                "fields": {
                    "invoice_number": inv["invoice_number"],
                    "invoice_date": inv["invoice_date"],
                    "vendor_name": inv["vendor_name"],
                    "subtotal": inv["subtotal"],
                    "tax": inv["tax"],
                    "total": inv["total"],
                    "line_items": inv["line_items"],
                },
            }
        )

    GROUND_TRUTH_PATH.write_text(json.dumps(ground_truth, indent=2) + "\n", encoding="utf-8")
    return ground_truth


if __name__ == "__main__":
    data = generate_all()
    clean_n = sum(1 for d in data if d["category"] == "clean")
    tricky_n = sum(1 for d in data if d["category"] == "tricky")
    print(f"Generated {len(data)} synthetic invoices ({clean_n} clean, {tricky_n} tricky) in {PDF_DIR}")
