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

function resolveBand(confidence, fallbackBand) {
  if (typeof confidence === "number" && !Number.isNaN(confidence)) {
    if (confidence >= 0.85) return "high";
    if (confidence >= 0.75) return "medium";
    return "low";
  }
  return fallbackBand || "low";
}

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

/* Crisp inline SVG icons */
function IconDocument() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="8" y1="13" x2="16" y2="13" />
      <line x1="8" y1="17" x2="13" y2="17" />
    </svg>
  );
}

function IconUpload() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="17 8 12 3 7 8" />
      <line x1="12" y1="3" x2="12" y2="15" />
    </svg>
  );
}

function IconDownload() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  );
}

function IconCheckCircle() {
  return (
    <svg className="banner-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
      <polyline points="22 4 12 14.01 9 11.01" />
    </svg>
  );
}

function IconAlertTriangle() {
  return (
    <svg className="banner-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
      <line x1="12" y1="9" x2="12" y2="13" />
      <line x1="12" y1="17" x2="12.01" y2="17" />
    </svg>
  );
}

function IconShield() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
    </svg>
  );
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
  const [copiedRaw, setCopiedRaw] = useState(false);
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

  function syncEditableState(data) {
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
  }

  function applyResult(data, sampleId = null) {
    setResult(data);
    setSelectedSampleId(sampleId);
    syncEditableState(data);
    setCopiedRaw(false);
    setError("");
  }

  function handleResetEdits() {
    if (!result) return;
    syncEditableState(result);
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

  async function handleCopyRaw() {
    if (!result?.raw_text_preview) return;
    try {
      await navigator.clipboard.writeText(result.raw_text_preview);
      setCopiedRaw(true);
      setTimeout(() => setCopiedRaw(false), 1800);
    } catch {
      // Ignore clipboard permission errors
    }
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

  const sampleCounts = useMemo(() => {
    const clean = samples.filter((s) => s.category === "clean").length;
    const tricky = samples.filter((s) => s.category === "tricky").length;
    return { all: samples.length, clean, tricky };
  }, [samples]);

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

  const featuredClean = useMemo(
    () => samples.find((s) => s.category === "clean"),
    [samples]
  );
  const featuredTricky = useMemo(
    () => samples.find((s) => s.id === "inv_21") || samples.find((s) => s.category === "tricky"),
    [samples]
  );

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-group">
          <div className="brand-icon">
            <IconDocument />
          </div>
          <div>
            <h1>Document Intelligence</h1>
            <p>
              Extract invoice fields, inspect calibrated confidence scores, fix flagged values inline, and export clean JSON/CSV.
            </p>
          </div>
        </div>
        <div className="topbar-pills">
          <div className="status-pill" title={health ? "Extraction API online" : "Checking API status"}>
            <span className={`status-dot ${health ? "" : "offline"}`} />
            {health ? "API Ready" : "Connecting..."}
          </div>
          <div
            className="privacy-pill"
            title="Backend deletes uploaded temp files inside a finally block immediately after processing."
          >
            <IconShield />
            Zero-retention uploads
          </div>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <section className="card">
            <h2 className="section-title">
              <span>Upload invoice</span>
              <span className="badge badge-neutral">Max 10 MB</span>
            </h2>
            <div
              className={`dropzone ${dragActive ? "active" : ""}`}
              role="button"
              tabIndex={0}
              onClick={() => fileInputRef.current?.click()}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  fileInputRef.current?.click();
                }
              }}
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
              <div className="dropzone-icon">
                <IconUpload />
              </div>
              <strong>Drop invoice here or click to browse</strong>
              <span className="dropzone-hint">
                {health && !health.tesseract_available
                  ? "Embedded PDFs supported (Tesseract optional for images)"
                  : "Supports embedded PDFs and scanned images"}
              </span>
              <div className="format-pills">
                <span className="format-pill">PDF</span>
                <span className="format-pill">PNG</span>
                <span className="format-pill">JPG</span>
              </div>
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
            <div className="sample-filter" role="tablist" aria-label="Filter samples">
              {[
                { id: "all", label: `All (${sampleCounts.all})` },
                { id: "clean", label: `Clean (${sampleCounts.clean})` },
                { id: "tricky", label: `Tricky (${sampleCounts.tricky})` },
              ].map((f) => (
                <button
                  key={f.id}
                  type="button"
                  role="tab"
                  aria-selected={sampleFilter === f.id}
                  className={`filter-btn ${sampleFilter === f.id ? "active" : ""}`}
                  onClick={() => setSampleFilter(f.id)}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <div className="sample-list">
              {filteredSamples.map((s) => {
                const isTricky = s.category === "tricky";
                return (
                  <button
                    key={s.id}
                    type="button"
                    className={`sample-item ${selectedSampleId === s.id ? "selected" : ""}`}
                    onClick={() => handleSelectSample(s.id)}
                  >
                    <div className="sample-row">
                      <span className="sample-name">{s.filename}</span>
                      <span className={`badge ${isTricky ? "badge-low" : "badge-high"}`}>
                        <span className="badge-dot" />
                        {isTricky ? "Tricky" : "Clean"}
                      </span>
                    </div>
                    <div className="sample-meta">
                      <span>{s.layout} layout</span>
                      {s.tricky_reason && (
                        <>
                          <span>·</span>
                          <span className="sample-reason">
                            {s.tricky_reason.replaceAll("_", " ")}
                          </span>
                        </>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        </aside>

        <main>
          {error && (
            <div className="banner banner-warn" role="alert" style={{ marginTop: 0, marginBottom: 16 }}>
              <IconAlertTriangle />
              <div>{error}</div>
            </div>
          )}

          {loading && (
            <div className="card empty-state">
              <div className="spinner" aria-hidden="true" />
              <h2>Extracting invoice fields...</h2>
              <p>Running text extraction, validation rules, and confidence calibration.</p>
            </div>
          )}

          {!loading && !result && (
            <div className="card empty-state">
              <div className="empty-icon">
                <IconDocument />
              </div>
              <h2>Select a sample or upload an invoice PDF</h2>
              <p>
                Try a clean invoice or a tricky edge case like <strong>inv_21.pdf</strong> (arithmetic total mismatch) or{" "}
                <strong>inv_23.pdf</strong> (garbled invoice number &amp; invalid date) to inspect confidence capping and human-review alerts.
              </p>
              {(featuredClean || featuredTricky) && (
                <div className="quick-samples">
                  {featuredClean && (
                    <button
                      type="button"
                      className="btn"
                      onClick={() => handleSelectSample(featuredClean.id)}
                    >
                      Try clean: {featuredClean.filename}
                    </button>
                  )}
                  {featuredTricky && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => handleSelectSample(featuredTricky.id)}
                    >
                      Try tricky: {featuredTricky.filename}
                    </button>
                  )}
                </div>
              )}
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
                      <span className={`badge ${result.needs_review ? "badge-low" : "badge-high"}`}>
                        <span className="badge-dot" />
                        {result.needs_review ? "Needs review" : "Ready"}
                      </span>
                    </div>
                    <div className="stat">
                      <span className="stat-label">Overall confidence</span>
                      <span className={bandClass(resolveBand(result.overall_confidence))}>
                        <span className="badge-dot" />
                        {pct(result.overall_confidence)}
                      </span>
                    </div>
                    <div className="stat">
                      <span className="stat-label">Alerts</span>
                      <span className="stat-value">{result.validation_issues.length}</span>
                    </div>
                    {editedCount > 0 && (
                      <div className="stat">
                        <span className="stat-label">Edits</span>
                        <span className="badge badge-info">{editedCount} modified</span>
                      </div>
                    )}
                  </div>

                  <div className="actions">
                    {editedCount > 0 && (
                      <button type="button" className="btn btn-ghost btn-small" onClick={handleResetEdits}>
                        Reset edits
                      </button>
                    )}
                    <button type="button" className="btn" onClick={handleExportJson}>
                      <IconDownload />
                      Export JSON
                    </button>
                    <button type="button" className="btn btn-primary" onClick={handleExportCsv}>
                      <IconDownload />
                      Export CSV
                    </button>
                  </div>
                </div>

                {liveMath && liveMath.checks.length > 0 && (
                  <div className={`banner ${liveMath.allOk ? "banner-ok" : "banner-warn"}`}>
                    {liveMath.allOk ? <IconCheckCircle /> : <IconAlertTriangle />}
                    <div>
                      <strong>Live arithmetic check:</strong>{" "}
                      {liveMath.checks.map((c, idx) => (
                        <span key={idx}>
                          {idx > 0 ? " · " : ""}
                          <strong>{c.ok ? "PASS" : "FAIL"}</strong> — {c.label}
                          {!c.ok ? ` (off by $${c.diff.toFixed(2)})` : ""}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </section>

              {result.validation_issues.length > 0 && (
                <section className="card">
                  <h2 className="section-title">
                    <span className="section-title-left">
                      Validation alerts
                      <span className="badge badge-low">{result.validation_issues.length}</span>
                    </span>
                  </h2>
                  <ul className="issue-list">
                    {result.validation_issues.map((issue, idx) => (
                      <li
                        key={idx}
                        className={`issue-item ${
                          issue.severity === "error" ? "issue-error" : "issue-warning"
                        }`}
                      >
                        <span
                          className={`badge ${
                            issue.severity === "error" ? "badge-low" : "badge-medium"
                          }`}
                        >
                          <span className="badge-dot" />
                          {issue.severity}
                        </span>
                        <div>
                          <strong>{issue.field}</strong>{" "}
                          <span className="issue-code">({issue.code})</span>: {issue.message}
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <section className="card">
                <h2 className="section-title">
                  <span>Extracted fields (inline editable)</span>
                  <span className="badge badge-neutral">
                    {result.source_type === "pdf_embedded_text" ? "Embedded PDF text" : "Tesseract OCR"}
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
                        const band = resolveBand(meta.confidence, meta.confidence_band);
                        const rowCls = meta.needs_review
                          ? band === "low"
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
                                aria-label={FIELD_LABELS[key]}
                                className={`field-input ${NUMERIC_FIELDS.has(key) ? "num" : ""} ${
                                  isEdited ? "edited" : ""
                                }`}
                                value={editedValues[key] ?? ""}
                                placeholder={meta.value === null ? "Missing — enter manually" : ""}
                                onChange={(e) => handleFieldChange(key, e.target.value)}
                              />
                            </td>
                            <td>
                              <span className={bandClass(band)}>
                                <span className="badge-dot" />
                                {pct(meta.confidence)}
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
                  <span className="section-title-left">
                    Line items ({editedItems.length})
                    <span className={bandClass(resolveBand(result.line_items_confidence))}>
                      <span className="badge-dot" />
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
                              aria-label={`Line item ${idx + 1} description`}
                              className="field-input"
                              value={item.description}
                              onChange={(e) => handleItemChange(idx, "description", e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              type="text"
                              aria-label={`Line item ${idx + 1} quantity`}
                              className="field-input num"
                              value={item.quantity}
                              onChange={(e) => handleItemChange(idx, "quantity", e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              type="text"
                              aria-label={`Line item ${idx + 1} unit price`}
                              className="field-input num"
                              value={item.unit_price}
                              onChange={(e) => handleItemChange(idx, "unit_price", e.target.value)}
                            />
                          </td>
                          <td>
                            <input
                              type="text"
                              aria-label={`Line item ${idx + 1} amount`}
                              className="field-input num"
                              value={item.amount}
                              onChange={(e) => handleItemChange(idx, "amount", e.target.value)}
                            />
                          </td>
                          <td style={{ textAlign: "right" }}>
                            <button
                              type="button"
                              className="btn btn-ghost btn-small"
                              onClick={() => handleRemoveLineItem(idx)}
                            >
                              Remove
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                    {liveMath && (
                      <tfoot>
                        <tr>
                          <td colSpan={3} style={{ textAlign: "right", color: "var(--muted)" }}>
                            Computed line items sum
                          </td>
                          <td style={{ textAlign: "right", fontFamily: "JetBrains Mono, monospace" }}>
                            ${liveMath.itemsSum.toFixed(2)}
                          </td>
                          <td />
                        </tr>
                      </tfoot>
                    )}
                  </table>
                </div>
              </section>

              <section className="card">
                <div className="section-title" style={{ marginBottom: 0 }}>
                  <span>Extracted text preview</span>
                  <div className="actions">
                    {showRaw && result.raw_text_preview && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-small"
                        onClick={handleCopyRaw}
                      >
                        {copiedRaw ? "Copied" : "Copy text"}
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn btn-small"
                      onClick={() => setShowRaw((v) => !v)}
                    >
                      {showRaw ? "Hide" : "Show"}
                    </button>
                  </div>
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
