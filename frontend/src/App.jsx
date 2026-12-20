import { useEffect, useMemo, useRef, useState } from "react";

const API_BASE = import.meta.env.VITE_API_URL || "/api";

const FIELD_ORDER = [
  "invoice_number",
  "invoice_date",
  "vendor_name",
  "subtotal",
  "tax",
  "total",
];

const FIELD_LABELS = {
  invoice_number: "Invoice Number",
  invoice_date: "Invoice Date",
  vendor_name: "Vendor Name",
  subtotal: "Subtotal",
  tax: "Tax",
  total: "Total",
};

const NUMERIC_FIELDS = new Set(["subtotal", "tax", "total"]);

function bandClass(band) {
  if (band === "high") return "badge badge-high";
  if (band === "medium") return "badge badge-medium";
  return "badge badge-low";
}

function pct(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

function toNumber(raw) {
  const cleaned = String(raw ?? "").replace(/[$,\s]/g, "");
  if (cleaned === "") return null;
  const num = Number(cleaned);
  return Number.isFinite(num) ? num : null;
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export default function App() {
  const [samples, setSamples] = useState([]);
  const [sampleFilter, setSampleFilter] = useState("all");
  const [selectedSampleId, setSelectedSampleId] = useState(null);
  const [result, setResult] = useState(null);
  const [editedValues, setEditedValues] = useState({});
  const [editedItems, setEditedItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const [showRaw, setShowRaw] = useState(false);
  const [health, setHealth] = useState(null);
  const fileInputRef = useRef(null);

  useEffect(() => {
    fetch(`${API_BASE}/health`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => setHealth(data))
      .catch(() => setHealth(null));

    fetch(`${API_BASE}/samples`)
      .then((r) => {
        if (!r.ok) throw new Error("Could not load sample invoices from API.");
        return r.json();
      })
      .then((data) => setSamples(data))
      .catch((err) => setError(err.message));
  }, []);

  function applyResult(data, sampleId = null) {
    setResult(data);
    setSelectedSampleId(sampleId);
    const initialFields = {};
    for (const key of FIELD_ORDER) {
      const raw = data.fields?.[key]?.value;
      initialFields[key] = raw === null || raw === undefined ? "" : String(raw);
    }
    setEditedValues(initialFields);
    setEditedItems(
      (data.line_items || []).map((item) => ({
        description: item.description,
        quantity: String(item.quantity),
        unit_price: String(item.unit_price),
        amount: String(item.amount),
      }))
    );
    setError("");
  }

  async function handleSelectSample(sampleId) {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/samples/${encodeURIComponent(sampleId)}/extract`, {
        method: "POST",
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `Failed to extract sample (${res.status}).`);
      }
      const data = await res.json();
      applyResult(data, sampleId);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleFileUpload(file) {
    if (!file) return;
    setLoading(true);
    setError("");
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await fetch(`${API_BASE}/extract`, {
        method: "POST",
        body: form,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `Upload failed (${res.status}).`);
      }
      const data = await res.json();
      applyResult(data, null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function handleFieldChange(key, value) {
    setEditedValues((prev) => ({ ...prev, [key]: value }));
  }

  function handleItemChange(idx, prop, value) {
    setEditedItems((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, [prop]: value } : item))
    );
  }

  function handleAddLineItem() {
    setEditedItems((prev) => [
      ...prev,
      { description: "", quantity: "1", unit_price: "0.00", amount: "0.00" },
    ]);
  }

  function handleRemoveLineItem(idx) {
    setEditedItems((prev) => prev.filter((_, i) => i !== idx));
  }

  // Live arithmetic re-check whenever user edits numbers
  const liveMath = useMemo(() => {
    if (!result) return null;
    const subtotal = toNumber(editedValues.subtotal);
    const tax = toNumber(editedValues.tax);
    const total = toNumber(editedValues.total);
    const itemsSum = editedItems.reduce((acc, item) => acc + (toNumber(item.amount) || 0), 0);
    const roundedItemsSum = Math.round(itemsSum * 100) / 100;

    const checks = [];
    if (editedItems.length > 0 && subtotal !== null) {
      const diff = Math.abs(roundedItemsSum - subtotal);
      checks.push({
        label: `Line items sum ($${roundedItemsSum.toFixed(2)}) vs subtotal ($${subtotal.toFixed(2)})`,
        ok: diff <= 0.02,
        diff,
      });
    }
    if (subtotal !== null && tax !== null && total !== null) {
      const expected = Math.round((subtotal + tax) * 100) / 100;
      const diff = Math.abs(expected - total);
      checks.push({
        label: `Subtotal + tax ($${expected.toFixed(2)}) vs total ($${total.toFixed(2)})`,
        ok: diff <= 0.02,
        diff,
      });
    }
    const allOk = checks.length > 0 && checks.every((c) => c.ok);
    return { checks, allOk, itemsSum: roundedItemsSum };
  }, [result, editedValues, editedItems]);

  function buildExportPayload() {
    const fields = {};
    for (const key of FIELD_ORDER) {
      const orig = result.fields[key] || {};
      const rawVal = editedValues[key];
      const finalVal = NUMERIC_FIELDS.has(key) ? toNumber(rawVal) : rawVal;
      fields[key] = {
        value: finalVal,
        confidence: orig.confidence,
        needs_review: orig.needs_review,
      };
    }
    return {
      filename: result.filename,
      fields,
      line_items: editedItems.map((it) => ({
        description: it.description,
        quantity: toNumber(it.quantity) ?? 0,
        unit_price: toNumber(it.unit_price) ?? 0,
        amount: toNumber(it.amount) ?? 0,
      })),
      validation_issues: result.validation_issues,
      needs_review: result.needs_review,
      overall_confidence: result.overall_confidence,
    };
  }

  function handleExportJson() {
    if (!result) return;
    const payload = buildExportPayload();
    const stem = result.filename.replace(/\.[^.]+$/, "") || "invoice";
    const blob = new Blob([JSON.stringify(payload, null, 2) + "\n"], {
      type: "application/json",
    });
    downloadBlob(blob, `${stem}_reviewed.json`);
  }

  async function handleExportCsv() {
    if (!result) return;
    setError("");
    const payload = buildExportPayload();
    const stem = result.filename.replace(/\.[^.]+$/, "") || "invoice";
    try {
      const res = await fetch(`${API_BASE}/export/csv`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(`CSV export failed (${res.status}).`);
      const blob = await res.blob();
      downloadBlob(blob, `${stem}_reviewed.csv`);
    } catch (err) {
      setError(err.message);
    }
  }

  const filteredSamples = useMemo(() => {
    if (sampleFilter === "all") return samples;
    return samples.filter((s) => s.category === sampleFilter);
  }, [samples, sampleFilter]);

  const editedCount = useMemo(() => {
    if (!result) return 0;
    return FIELD_ORDER.filter((key) => {
      const orig = result.fields[key]?.value;
      const origStr = orig === null || orig === undefined ? "" : String(orig);
      return editedValues[key] !== origStr;
    }).length;
  }, [result, editedValues]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <h1>Document Intelligence — Invoice Review</h1>
          <p>
            Extract fields, inspect calibrated confidence scores, fix flagged values inline, and export clean JSON/CSV.
          </p>
        </div>
        <div className="privacy-pill" title="Backend deletes uploaded temp files inside a finally block immediately after processing.">
          Privacy-first: uploads deleted after processing
        </div>
      </header>

      <div className="workspace">
        <aside>
          <section className="card">
            <h2 className="section-title">Upload invoice</h2>
            <div
              className={`dropzone ${dragActive ? "active" : ""}`}
              onClick={() => fileInputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFileUpload(e.dataTransfer.files?.[0]);
              }}
            >
              <strong>Drop a PDF, PNG, or JPG</strong>
              <span>
                {health && !health.tesseract_available
                  ? "Embedded PDFs supported (Tesseract optional for images)"
                  : "or click to browse local file"}
              </span>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
                hidden
                onChange={(e) => {
                  handleFileUpload(e.target.files?.[0]);
                  e.target.value = "";
                }}
              />
            </div>
          </section>

          <section className="card">
            <h2 className="section-title">
              <span>Synthetic samples</span>
              <span className="badge badge-neutral">{samples.length}</span>
            </h2>
            <div className="sample-filter">
              {["all", "clean", "tricky"].map((f) => (
                <button
                  key={f}
                  type="button"
                  className={`filter-btn ${sampleFilter === f ? "active" : ""}`}
                  onClick={() => setSampleFilter(f)}
                >
                  {f.charAt(0).toUpperCase() + f.slice(1)}
                </button>
              ))}
            </div>
            <div className="sample-list">
              {filteredSamples.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`sample-item ${selectedSampleId === s.id ? "selected" : ""}`}
                  onClick={() => handleSelectSample(s.id)}
                >
                  <div className="sample-row">
                    <span className="sample-name">{s.filename}</span>
                    <span
                      className={`badge ${
                        s.category === "tricky" ? "badge-low" : "badge-high"
                      }`}
                    >
                      {s.category}
                    </span>
                  </div>
                  <span className="sample-meta">
                    {s.layout} layout{s.tricky_reason ? ` · ${s.tricky_reason.replaceAll("_", " ")}` : ""}
                  </span>
                </button>
              ))}
            </div>
          </section>
        </aside>

        <main>
          {error && (
            <div className="banner banner-warn" role="alert" style={{ marginTop: 0, marginBottom: 16 }}>
              {error}
            </div>
          )}

          {loading && (
            <div className="card empty-state">
              <h2>Extracting invoice fields...</h2>
              <p>Running text extraction, validation rules, and confidence calibration.</p>
            </div>
          )}

          {!loading && !result && (
            <div className="card empty-state">
              <h2>Select a sample or upload an invoice PDF</h2>
              <p>
                Try <strong>inv_21.pdf</strong> (arithmetic total mismatch) or{" "}
                <strong>inv_23.pdf</strong> (garbled invoice number & invalid date) to see confidence capping and human-review flags.
              </p>
            </div>
          )}

          {!loading && result && (
            <>
              <section className="card">
                <div className="summary-bar">
                  <div className="summary-stats">
                    <div className="stat">
                      <span className="stat-label">Document</span>
                      <span className="stat-value">{result.filename}</span>
                    </div>
                    <div className="stat">
                      <span className="stat-label">Status</span>
                      <span
                        className={`badge ${
                          result.needs_review ? "badge-low" : "badge-high"
                        }`}
                      >
                        {result.needs_review ? "Needs review" : "Ready"}
                      </span>
                    </div>
                    <div className="stat">
                      <span className="stat-label">Overall confidence</span>
                      <span className="stat-value">{pct(result.overall_confidence)}</span>
                    </div>
                    <div className="stat">
                      <span className="stat-label">Alerts</span>
                      <span className="stat-value">{result.validation_issues.length}</span>
                    </div>
                    {editedCount > 0 && (
                      <div className="stat">
                        <span className="stat-label">Edits</span>
                        <span className="badge badge-neutral">{editedCount} modified</span>
                      </div>
                    )}
                  </div>

                  <div className="actions">
                    <button type="button" className="btn" onClick={handleExportJson}>
                      Export JSON
                    </button>
                    <button type="button" className="btn btn-primary" onClick={handleExportCsv}>
                      Export CSV
                    </button>
                  </div>
                </div>

                {liveMath && liveMath.checks.length > 0 && (
                  <div className={`banner ${liveMath.allOk ? "banner-ok" : "banner-warn"}`}>
                    <strong>Live arithmetic check:</strong>{" "}
                    {liveMath.checks.map((c, idx) => (
                      <span key={idx}>
                        {idx > 0 ? " · " : ""}
                        {c.ok ? "PASS" : "FAIL"} — {c.label}
                        {!c.ok ? ` (off by $${c.diff.toFixed(2)})` : ""}
                      </span>
                    ))}
                  </div>
                )}
              </section>

              <section className="card">
                <h2 className="section-title">
                  <span>Extracted fields (inline editable)</span>
                  <span className="sample-meta">
                    source: {result.source_type === "pdf_embedded_text" ? "embedded PDF text" : "Tesseract OCR"}
                  </span>
                </h2>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Field</th>
                        <th>Value</th>
                        <th>Confidence</th>
                        <th>Status</th>
                        <th>Source snippet</th>
                      </tr>
                    </thead>
                    <tbody>
                      {FIELD_ORDER.map((key) => {
                        const meta = result.fields[key];
                        if (!meta) return null;
                        const origStr =
                          meta.value === null || meta.value === undefined ? "" : String(meta.value);
                        const isEdited = editedValues[key] !== origStr;
                        const rowCls = meta.needs_review
                          ? meta.confidence < 0.6
                            ? "row-flagged"
                            : "row-warn"
                          : "";
                        return (
                          <tr key={key} className={rowCls}>
                            <td>
                              <strong>{FIELD_LABELS[key]}</strong>
                              {meta.notes?.length > 0 && (
                                <div className="field-note">{meta.notes[0]}</div>
                              )}
                            </td>
                            <td>
                              <input
                                type="text"
                                className={`field-input ${NUMERIC_FIELDS.has(key) ? "num" : ""} ${
                                  isEdited ? "edited" : ""
                                }`}
                                value={editedValues[key] ?? ""}
                                placeholder={meta.value === null ? "Missing — enter manually" : ""}
                                onChange={(e) => handleFieldChange(key, e.target.value)}
                              />
                            </td>
                            <td>
                              <span className={bandClass(meta.confidence_band)}>
                                {pct(meta.confidence)} {meta.confidence_band}
                              </span>
                            </td>
                            <td>
                              {meta.needs_review ? (
                                <span className="badge badge-low">Review</span>
                              ) : (
                                <span className="badge badge-high">OK</span>
                              )}
                            </td>
                            <td>
                              <div className="raw-snippet" title={meta.raw_match || "Not found"}>
                                {meta.raw_match || "—"}
                              </div>
                              {meta.line_number && (
                                <div className="sample-meta">line {meta.line_number}</div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="card">
                <h2 className="section-title">
                  <span>
                    Line items ({editedItems.length}){" "}
                    <span className={bandClass(result.line_items_confidence >= 0.85 ? "high" : result.line_items_confidence >= 0.6 ? "medium" : "low")}>
                      {pct(result.line_items_confidence)}
                    </span>
                  </span>
                  <button type="button" className="btn btn-small" onClick={handleAddLineItem}>
                    + Add row
                  </button>
                </h2>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Description</th>
                        <th style={{ textAlign: "right" }}>Qty</th>
                        <th style={{ textAlign: "right" }}>Unit Price</th>
                        <th style={{ textAlign: "right" }}>Amount</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {editedItems.map((item, idx) => (
                        <tr key={idx}>
                          <td>
                            <input
                              type="text"
                              className="field-input"
                              value={item.description}
                              onChange={(e) => handleItemChange(idx, "description", e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              type="text"
                              className="field-input num"
                              value={item.quantity}
                              onChange={(e) => handleItemChange(idx, "quantity", e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              type="text"
                              className="field-input num"
                              value={item.unit_price}
                              onChange={(e) => handleItemChange(idx, "unit_price", e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              type="text"
                              className="field-input num"
                              value={item.amount}
                              onChange={(e) => handleItemChange(idx, "amount", e.target.value)}
                            />
                          </td>
                          <td style={{ textAlign: "right" }}>
                            <button
                              type="button"
                              className="btn btn-small"
                              onClick={() => handleRemoveLineItem(idx)}
                            >
                              Remove
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              {result.validation_issues.length > 0 && (
                <section className="card">
                  <h2 className="section-title">Validation alerts</h2>
                  <ul className="issue-list">
                    {result.validation_issues.map((issue, idx) => (
                      <li key={idx} className="issue-item">
                        <span
                          className={`badge ${
                            issue.severity === "error" ? "badge-low" : "badge-medium"
                          }`}
                        >
                          {issue.severity}
                        </span>
                        <div>
                          <strong>{issue.field}</strong> ({issue.code}): {issue.message}
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section className="card">
                <div className="section-title" style={{ marginBottom: 0 }}>
                  <span>Extracted text preview</span>
                  <button
                    type="button"
                    className="btn btn-small"
                    onClick={() => setShowRaw((v) => !v)}
                  >
                    {showRaw ? "Hide" : "Show"}
                  </button>
                </div>
                {showRaw && <pre className="preview-pre">{result.raw_text_preview}</pre>}
              </section>
            </>
          )}
        </main>
      </div>
    </div>
  );
}
