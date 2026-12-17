"use client";

import { ChangeEvent, DragEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const FIELDS = [
  ["order_id", "Order ID", false],
  ["order_date", "Order Date", true],
  ["product_name", "Product Name", true],
  ["product_category", "Product Category", false],
  ["quantity", "Quantity", true],
  ["unit_price", "Unit Price", true],
  ["revenue", "Revenue", false],
  ["unit_cost", "Unit Cost", false],
  ["discount", "Discount", false],
  ["customer_id", "Customer ID", false],
  ["region", "Region", false],
  ["sales_channel", "Sales Channel", false],
] as const;

type FieldKey = (typeof FIELDS)[number][0];
type Issue = { code: string; message: string; column?: string; rows: number[]; severity: string; count: number };
type QualitySummary = {
  error_count: number;
  warning_count: number;
  issue_count: number;
  valid_rows: number;
  rejected_rows: number;
  missing_value_count: number;
  duplicate_rows: number;
};
type Preview = {
  filename: string;
  columns: string[];
  mapping: Record<FieldKey, string | null>;
  required_fields: string[];
  row_count: number;
  summary: {
    error_count: number;
    warning_count: number;
    issue_count: number;
    valid_rows: number;
    rejected_rows: number;
    missing_value_count: number;
    duplicate_rows: number;
  };
  issues: Issue[];
  preview: Record<string, string>[];
};
type Dataset = {
  id: string;
  filename: string;
  uploaded_at: string;
  record_count: number;
  validation_status: string;
  mapping: Record<FieldKey, string | null>;
  validation_summary: Issue[];
  quality_summary: QualitySummary;
};
type SaleRecord = {
  id: number;
  row_number: number;
  order_id: string | null;
  order_date: string | null;
  product_name: string | null;
  product_category: string | null;
  quantity: number | null;
  unit_price: number | null;
  revenue: number | null;
  unit_cost: number | null;
  region: string | null;
  sales_channel: string | null;
  row_errors: Issue[];
};

function errorText(body: unknown, fallback: string) {
  if (!body || typeof body !== "object" || !("detail" in body)) return fallback;
  const detail = (body as { detail: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

function uploadForm<T>(path: string, form: FormData, onProgress: (percent: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `${API}${path}`);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    request.onerror = () => reject(new Error("Could not reach the API. Check that the backend is running."));
    request.onload = () => {
      let body: unknown;
      try { body = JSON.parse(request.responseText); } catch { body = null; }
      if (request.status >= 200 && request.status < 300) resolve(body as T);
      else reject(new Error(errorText(body, `Upload failed with status ${request.status}.`)));
    };
    request.send(form);
  });
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorText(body, `Request failed with status ${response.status}.`));
  return body as T;
}

export default function Home() {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Partial<Record<FieldKey, string | null>>>({});
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [records, setRecords] = useState<SaleRecord[]>([]);
  const [recordTotal, setRecordTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [progress, setProgress] = useState(0);
  const [busy, setBusy] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dragging, setDragging] = useState(false);
  const [maxUploadMb, setMaxUploadMb] = useState(50);

  const selectedDataset = useMemo(() => datasets.find((item) => item.id === selectedId) ?? null,
    [datasets, selectedId]);

  const refreshDatasets = useCallback(async (preferredId?: string) => {
    const response = await api<{ items: Dataset[] }>("/api/datasets");
    setDatasets(response.items);
    setSelectedId((currentId) => {
      const nextId = preferredId ?? currentId;
      return nextId && response.items.some((item) => item.id === nextId)
        ? nextId
        : response.items[0]?.id ?? "";
    });
  }, []);

  const loadRecords = useCallback(async (datasetId: string, pageOffset = 0) => {
    if (!datasetId) { setRecords([]); setRecordTotal(0); return; }
    const response = await api<{ items: SaleRecord[]; total: number }>(
      `/api/datasets/${encodeURIComponent(datasetId)}/records?offset=${pageOffset}&limit=20`
    );
    setRecords(response.items);
    setRecordTotal(response.total);
  }, []);

  useEffect(() => {
    Promise.all([
      refreshDatasets(),
      api<{ max_file_size_mb: number }>("/api/imports/settings").then((settings) => setMaxUploadMb(settings.max_file_size_mb)),
    ]).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not connect to the API."));
  }, [refreshDatasets]);

  useEffect(() => {
    if (!selectedId) { setRecords([]); setRecordTotal(0); return; }
    loadRecords(selectedId, offset).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load dataset records."));
  }, [selectedId, offset, loadRecords]);

  const reviewFile = async (selectedFile: File) => {
    if (selectedFile.size > maxUploadMb * 1024 * 1024) {
      setPreview(null);
      setFile(null);
      setMapping({});
      setError(`This file is larger than the ${maxUploadMb} MB upload limit.`);
      return;
    }
    setFile(selectedFile);
    setPreview(null);
    setMapping({});
    setAcknowledged(false);
    setError("");
    setNotice("");
    setProgress(0);
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", selectedFile);
      const result = await uploadForm<Preview>("/api/imports/preview", form, setProgress);
      setPreview(result);
      setMapping(result.mapping);
      setNotice(`Read ${result.row_count.toLocaleString()} source rows. Nothing has been imported yet.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not preview this CSV.");
    } finally {
      setBusy(false);
      setProgress(0);
    }
  };

  const chooseFile = (event: ChangeEvent<HTMLInputElement>) => {
    const selectedFile = event.target.files?.[0];
    if (selectedFile) void reviewFile(selectedFile);
    event.target.value = "";
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const selectedFile = event.dataTransfer.files?.[0];
    if (selectedFile) void reviewFile(selectedFile);
  };

  const updateMapping = (field: FieldKey, value: string) => {
    setMapping((current) => ({ ...current, [field]: value || null }));
    setAcknowledged(false);
  };

  const revalidate = async () => {
    if (!file) return;
    setBusy(true); setError(""); setNotice(""); setProgress(0);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("mapping", JSON.stringify(mapping));
      const result = await uploadForm<Preview>("/api/imports/validate", form, setProgress);
      setPreview(result);
      setNotice("Validation reflects the current mapping. Source rows remain unchanged.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not validate this mapping.");
    } finally { setBusy(false); setProgress(0); }
  };

  const importDataset = async () => {
    if (!file || !preview) return;
    setBusy(true); setError(""); setNotice(""); setProgress(0);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("mapping", JSON.stringify(mapping));
      const created = await uploadForm<Dataset>("/api/datasets/import", form, setProgress);
      await refreshDatasets(created.id);
      setSelectedId(created.id);
      setOffset(0);
      setNotice(`Imported ${created.record_count.toLocaleString()} rows to “${created.filename}”. Original CSV values are retained.`);
      setPreview(null); setFile(null); setMapping({}); setAcknowledged(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Import failed. No dataset was created.");
    } finally { setBusy(false); setProgress(0); }
  };

  const deleteDataset = async () => {
    if (!selectedDataset) return;
    const confirmed = window.confirm(
      `Delete “${selectedDataset.filename}” and all ${selectedDataset.record_count.toLocaleString()} imported rows? This cannot be undone.`
    );
    if (!confirmed) return;
    setError(""); setNotice("");
    try {
      await api(`/api/datasets/${encodeURIComponent(selectedDataset.id)}`, { method: "DELETE" });
      setNotice(`Deleted “${selectedDataset.filename}”.`);
      await refreshDatasets();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not delete this dataset.");
    }
  };

  const requiredFieldsMapped = ["order_date", "product_name", "quantity", "unit_price"]
    .every((field) => Boolean(mapping[field as FieldKey]));
  const mappingNeedsReview = Boolean(preview && FIELDS.some(([field]) =>
    (mapping[field] ?? null) !== (preview.mapping[field] ?? null)
  ));

  return (
    <div className="workspace">
      <div className="page-wrap" id="top">
        <div className="page-heading">
          <div>
            <p className="eyebrow">DATA WORKSPACE <span>/</span> IMPORT CENTER</p>
            <h1>Bring your sales into focus.</h1>
            <p className="page-intro">Import a CSV, review its quality, and keep each source dataset organized in one place.</p>
          </div>
          <div className="privacy-pill"><span>◇</span> Private local storage</div>
        </div>

        {(error || notice) && <div className={`message-banner ${error ? "message-error" : "message-success"}`} role={error ? "alert" : "status"}>
          <span>{error ? "!" : "✓"}</span><p>{error || notice}</p><button onClick={() => { setError(""); setNotice(""); }} aria-label="Dismiss message">×</button>
        </div>}

        <div className="main-grid">
          <section className="panel import-panel">
            <div className="section-heading">
              <div><span className="step-index">01</span><div><h2>Upload a sales file</h2><p>Drop a CSV here or choose one from your device.</p></div></div>
              {preview && <span className="review-badge"><span /> Ready to review</span>}
            </div>

            <div className={`dropzone ${dragging ? "dropzone-active" : ""} ${busy ? "dropzone-busy" : ""}`}
              onDragEnter={(event) => { event.preventDefault(); setDragging(true); }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false); }}
              onDrop={onDrop}>
              <input ref={inputRef} type="file" accept=".csv,text/csv" onChange={chooseFile} aria-label="Choose a CSV file" />
              <div className="upload-icon"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 14v4.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V14" /></svg></div>
              <strong>{busy ? "Working with your file…" : file?.name ?? "Drop your CSV file here"}</strong>
              <p>CSV exports from Shopify, e-commerce platforms, or your own spreadsheet</p>
              <button className="button-secondary" type="button" onClick={() => inputRef.current?.click()} disabled={busy}>Browse files <span>↗</span></button>
              <small>Maximum file size: {maxUploadMb} MB <span>·</span> Your source rows are preserved</small>
              {busy && <div className="upload-progress" aria-label={`Upload progress ${progress}%`}><span style={{ width: `${Math.max(progress, 3)}%` }} /></div>}
            </div>

            {preview && <>
              <div className="section-heading sub-heading">
                <div><span className="step-index">02</span><div><h2>Map your columns</h2><p>Required fields are marked. Unmapped source fields remain in the raw record.</p></div></div>
                <button className="button-quiet" onClick={revalidate} disabled={busy}>↻ Revalidate</button>
              </div>
              <div className="mapping-grid">
                {FIELDS.map(([field, label, required]) => <label className="mapping-item" key={field}>
                  <span>{label}{required && <em>Required</em>}</span>
                  <select value={mapping[field] ?? ""} onChange={(event) => updateMapping(field, event.target.value)}>
                    <option value="">Not mapped</option>
                    {preview.columns.map((column) => <option value={column} key={column}
                      disabled={FIELDS.some(([otherField]) => otherField !== field && mapping[otherField] === column)}>{column}</option>)}
                  </select>
                </label>)}
              </div>

              <div className="section-heading sub-heading quality-heading">
                <div><span className="step-index">03</span><div><h2>Data quality review</h2><p>All source records are retained. Review issues before confirming the import.</p></div></div>
              </div>
              <div className="quality-cards">
                <div><span className="quality-number">{preview.summary.valid_rows.toLocaleString()}</span><span>Valid rows</span></div>
                <div className={preview.summary.rejected_rows ? "quality-card-error" : ""}><span className="quality-number">{preview.summary.rejected_rows.toLocaleString()}</span><span>Rejected rows*</span></div>
                <div className={preview.summary.missing_value_count ? "quality-card-warning" : ""}><span className="quality-number">{preview.summary.missing_value_count.toLocaleString()}</span><span>Missing values</span></div>
                <div className={preview.summary.duplicate_rows ? "quality-card-warning" : ""}><span className="quality-number">{preview.summary.duplicate_rows.toLocaleString()}</span><span>Duplicate rows</span></div>
              </div>
              <p className="quality-footnote">*Rows rejected by validation are still imported with their original values and issue details for review. {preview.summary.error_count} error types and {preview.summary.warning_count} warning types found.</p>
              {preview.issues.length > 0 ? <div className="table-scroll issue-scroll"><table className="issue-table"><thead><tr><th>Severity</th><th>Issue</th><th>Field</th><th>Rows</th></tr></thead><tbody>
                {preview.issues.map((issue, index) => <tr key={`${issue.code}-${issue.column}-${index}`}>
                  <td><span className={`severity severity-${issue.severity}`}>{issue.severity}</span></td>
                  <td>{issue.message}</td><td>{issue.column ?? "—"}</td>
                  <td>{issue.rows.length ? issue.rows.slice(0, 8).join(", ") + (issue.rows.length > 8 ? ` +${issue.rows.length - 8}` : "") : "—"}</td>
                </tr>)}
              </tbody></table></div> : <div className="clean-state"><span>✓</span> No quality issues found in the mapped fields.</div>}

              <div className="subsection-title"><div><strong>Data preview</strong><span>First {preview.preview.length} of {preview.row_count.toLocaleString()} source rows</span></div><span className="raw-preserved">RAW VALUES PRESERVED</span></div>
              <div className="table-scroll preview-scroll"><table><thead><tr>{preview.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>
                {preview.preview.map((row, index) => <tr key={index}>{preview.columns.map((column) => <td key={column}>{row[column] || <span className="empty-cell">blank</span>}</td>)}</tr>)}
              </tbody></table></div>

              <div className="confirm-row">
                <label><input type="checkbox" checked={acknowledged} onChange={(event) => setAcknowledged(event.target.checked)} />
                  <span>I reviewed the mapping and confirm all {preview.row_count.toLocaleString()} source rows, including rows with reported issues, should be imported.</span>
                </label>
                <button className="button-primary" onClick={importDataset} disabled={busy || !acknowledged || !requiredFieldsMapped || mappingNeedsReview}>
                  {busy ? "Importing…" : "Import dataset"}<span>→</span>
                </button>
              </div>
              {mapping.revenue && <p className="mapping-hint">Revenue is read from the selected source column; no value is calculated when this field is absent.</p>}
              {!requiredFieldsMapped && <p className="mapping-hint">Map all required fields before importing.</p>}
              {mappingNeedsReview && <p className="mapping-hint">Revalidate your updated mapping before importing.</p>}
            </>}
          </section>

          <aside className="panel datasets-panel">
            <div className="section-heading"><div><span className="dataset-icon">▤</span><div><h2>Your datasets</h2><p>{datasets.length} {datasets.length === 1 ? "independent dataset" : "independent datasets"}</p></div></div><span className="dataset-count">{datasets.length.toString().padStart(2, "0")}</span></div>
            {datasets.length === 0 ? <div className="empty-datasets"><div>▱</div><strong>No datasets yet</strong><p>After import, each dataset will be available here with its own records and validation report.</p></div> : <>
              <label className="dataset-select-label" htmlFor="dataset-select">ACTIVE DATASET</label>
              <select className="dataset-select" id="dataset-select" value={selectedId} onChange={(event) => { setOffset(0); setSelectedId(event.target.value); }}>
                {datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.filename} · {dataset.record_count.toLocaleString()} rows</option>)}
              </select>
              {selectedDataset && <>
                <div className="dataset-meta">
                  <div><span>FILE NAME</span><strong title={selectedDataset.filename}>{selectedDataset.filename}</strong></div>
                  <div><span>UPLOADED</span><strong>{new Date(selectedDataset.uploaded_at).toLocaleString()}</strong></div>
                  <div><span>RECORD COUNT</span><strong>{selectedDataset.record_count.toLocaleString()} rows</strong></div>
                  <div><span>VALIDATION</span><strong><span className={`dataset-status status-${selectedDataset.validation_status}`}>{selectedDataset.validation_status}</span></strong></div>
                </div>
                <div className="dataset-quality">
                  <span className="dataset-quality-label">QUALITY SNAPSHOT</span>
                  <div className="quality-cards">
                    <div><span className="quality-number">{selectedDataset.quality_summary.valid_rows.toLocaleString()}</span><span>Valid</span></div>
                    <div className={selectedDataset.quality_summary.rejected_rows ? "quality-card-error" : ""}><span className="quality-number">{selectedDataset.quality_summary.rejected_rows.toLocaleString()}</span><span>Rejected</span></div>
                    <div className={selectedDataset.quality_summary.missing_value_count ? "quality-card-warning" : ""}><span className="quality-number">{selectedDataset.quality_summary.missing_value_count.toLocaleString()}</span><span>Missing</span></div>
                    <div className={selectedDataset.quality_summary.duplicate_rows ? "quality-card-warning" : ""}><span className="quality-number">{selectedDataset.quality_summary.duplicate_rows.toLocaleString()}</span><span>Duplicates</span></div>
                  </div>
                  <p>*Rejected rows are retained for review.</p>
                </div>
                <div className="dataset-actions"><button className="button-danger" onClick={deleteDataset}>Delete dataset</button></div>
              </>}
            </>}
            <div className="dataset-note"><span>i</span><p>Each import is isolated. Deleting a dataset removes only its own imported rows.</p></div>
          </aside>
        </div>

        {selectedDataset && <section className="panel records-panel">
          <div className="section-heading records-heading"><div><span className="step-index">04</span><div><h2>Imported records</h2><p>Showing records from “{selectedDataset.filename}” only.</p></div></div>
            <span className="records-total">{recordTotal.toLocaleString()} total rows</span>
          </div>
          {records.length ? <div className="table-scroll"><table><thead><tr><th>CSV row</th><th>Order date</th><th>Product</th><th>Category</th><th>Qty</th><th>Unit price</th><th>Revenue</th><th>Region</th><th>Channel</th><th>Review</th></tr></thead><tbody>
            {records.map((record) => <tr key={record.id}><td>#{record.row_number}</td><td>{record.order_date ? record.order_date.slice(0, 10) : "—"}</td><td>{record.product_name ?? "—"}</td><td>{record.product_category ?? "—"}</td><td>{record.quantity ?? "—"}</td><td>{record.unit_price == null ? "—" : record.unit_price.toLocaleString("en-IN", { maximumFractionDigits: 4 })}</td><td>{record.revenue == null ? "—" : record.revenue.toLocaleString("en-IN", { maximumFractionDigits: 4 })}</td><td>{record.region ?? "—"}</td><td>{record.sales_channel ?? "—"}</td><td>{record.row_errors.length ? <span className="severity severity-error">{record.row_errors.length} issue{record.row_errors.length > 1 ? "s" : ""}</span> : <span className="record-ok">✓ Clean</span>}</td></tr>)}
          </tbody></table></div> : <div className="records-empty">No saved rows in this dataset.</div>}
          <div className="pagination"><span>Rows {records.length ? offset + 1 : 0}–{Math.min(offset + records.length, recordTotal)} of {recordTotal.toLocaleString()}</span><div>
            <button onClick={() => setOffset((value) => Math.max(0, value - 20))} disabled={offset === 0}>← Previous</button>
            <button onClick={() => setOffset((value) => value + 20)} disabled={offset + 20 >= recordTotal}>Next →</button>
          </div></div>
        </section>}

        <footer className="page-footer"><span>INSIGHTPILOT AI</span><span>Source values retained · Local SQLite storage · AI not required</span></footer>
      </div>
    </div>
  );
}
