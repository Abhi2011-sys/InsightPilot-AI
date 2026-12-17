"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
type Dataset = { id: string; filename: string; record_count: number; validation_status: string };
type Options = { categories: string[]; products: string[]; regions: string[]; min_date: string | null; max_date: string | null };
type Metric = { previous_value: number | null; change: number | null; change_percent: number | null };
type Item = { name: string; revenue: number | null; cost: number | null; profit: number | null; quantity: number | null; orders: number; contribution_percent: number | null };
type Dashboard = {
  dataset_id: string; filters: { start_date: string | null; end_date: string | null };
  summary: { total_revenue: number | null; total_cost: number | null; gross_profit: number | null; profit_margin: number | null; total_orders: number; order_count_label: string; units_sold: number | null; average_order_value: number | null; unique_customers: number | null; unique_customers_explanation: string; row_count: number; excluded_invalid_rows: number; excluded_duplicate_rows: number; excluded_rows: number; rows_missing_dates: number; rows_missing_cost: number; derived_revenue_rows: number; profit_explanation: string; revenue_explanation: string; order_explanation: string; margin_explanation: string };
  previous_period: { start_date: string; end_date: string; metrics: Record<string, Metric> } | null;
  timeseries: { granularity: string; items: { period: string; revenue: number | null; cost: number | null; profit: number | null; orders: number; quantity: number | null }[] };
  breakdowns: { category: Item[]; region: Item[]; product: Item[] };
  products: { top: Item[]; bottom: Item[] };
  data_quality: { total_rows: number; excluded_invalid_rows: number; excluded_duplicate_rows: number; included_rows: number; missing_date_rows: number };
  cost_basis: string | null; cost_basis_explanation: string;
};
type Settings = { currency_code: string | null; cost_basis: "unit" | "total" | null };

const chartColors = ["#818cf8", "#a78bfa", "#6366f1", "#38bdf8", "#34d399", "#fbbf24", "#f472b6", "#94a3b8"];
const number = (value: number | null | undefined, digits = 0) => value == null ? "—" : value.toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits });

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status}).`);
  return body as T;
}

export default function DashboardPage() {
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [datasetId, setDatasetId] = useState("");
  const [options, setOptions] = useState<Options | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [settings, setSettings] = useState<Settings>({ currency_code: null, cost_basis: null });
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [category, setCategory] = useState("");
  const [product, setProduct] = useState("");
  const [region, setRegion] = useState("");
  const [granularity, setGranularity] = useState("monthly");
  const [includeDuplicates, setIncludeDuplicates] = useState(false);
  const [busy, setBusy] = useState(true);
  const [savingSettings, setSavingSettings] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getJson<{ items: Dataset[] }>(`${API}/api/datasets`).then(({ items }) => {
      setDatasets(items); setDatasetId(items[0]?.id ?? "");
    }).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Could not load datasets."))
      .finally(() => setBusy(false));
  }, []);

  const loadDashboard = useCallback(async () => {
    if (!datasetId) { setDashboard(null); return; }
    setBusy(true); setError("");
    try {
      const query = new URLSearchParams({ granularity, include_duplicates: String(includeDuplicates) });
      if (startDate) query.set("start_date", startDate);
      if (endDate) query.set("end_date", endDate);
      if (category) query.set("category", category);
      if (product) query.set("product", product);
      if (region) query.set("region", region);
      const [data, filters, prefs] = await Promise.all([
        getJson<Dashboard>(`${API}/api/analytics/${encodeURIComponent(datasetId)}/dashboard?${query}`),
        getJson<Options & { dataset_id: string }>(`${API}/api/analytics/${encodeURIComponent(datasetId)}/filters`),
        getJson<Settings & { dataset_id: string }>(`${API}/api/analytics/${encodeURIComponent(datasetId)}/settings`),
      ]);
      setDashboard(data); setOptions(filters); setSettings({ currency_code: prefs.currency_code, cost_basis: prefs.cost_basis });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load analytics."); }
    finally { setBusy(false); }
  }, [datasetId, startDate, endDate, category, product, region, granularity, includeDuplicates]);

  useEffect(() => { if (datasetId) loadDashboard(); }, [datasetId, loadDashboard]);

  const formatMoney = useCallback((value: number | null | undefined) => {
    if (value == null) return "—";
    const amount = number(value, 2);
    return settings.currency_code ? `${settings.currency_code} ${amount}` : amount;
  }, [settings.currency_code]);

  const saveSettings = async (next: Settings) => {
    setSavingSettings(true); setError("");
    try {
      await getJson(`${API}/api/analytics/${encodeURIComponent(datasetId)}/settings`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(next),
      });
      setSettings(next); await loadDashboard();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save dataset settings."); }
    finally { setSavingSettings(false); }
  };

  const metrics = useMemo(() => {
    const s = dashboard?.summary;
    return [
      { label: "Total revenue", value: formatMoney(s?.total_revenue), key: "total_revenue", icon: "↗", hint: "Source or quantity × unit price" },
      { label: "Gross profit", value: formatMoney(s?.gross_profit), key: "gross_profit", icon: "◈", hint: "Only when cost data is verified" },
      { label: "Profit margin", value: s?.profit_margin == null ? "—" : `${number(s.profit_margin * 100, 1)}%`, key: null, icon: "%", hint: "Total profit ÷ total revenue" },
      { label: "Total orders", value: number(s?.total_orders), key: "total_orders", icon: "▤", hint: s?.order_count_label ?? "Distinct orders" },
      { label: "Units sold", value: number(s?.units_sold), key: "units_sold", icon: "□", hint: "Validated quantity total" },
      { label: "Average order value", value: formatMoney(s?.average_order_value), key: "average_order_value", icon: "◎", hint: "Revenue ÷ order count" },
      { label: "Total cost", value: formatMoney(s?.total_cost), key: "total_cost", icon: "⌁", hint: dashboard?.cost_basis_explanation ?? "Cost basis unverified" },
      { label: "Unique customers", value: number(s?.unique_customers), key: null, icon: "♙", hint: s?.unique_customers_explanation ?? "Customer IDs unavailable" },
    ];
  }, [dashboard, formatMoney]);

  const resetFilters = () => { setStartDate(""); setEndDate(""); setCategory(""); setProduct(""); setRegion(""); setGranularity("monthly"); setIncludeDuplicates(false); };
  const currencyChoices = ["", "INR", "USD", "EUR", "GBP", "CAD", "AUD", "SGD"];

  return <main className="dashboard-page" id="analytics">
    <div className="dash-heading"><div><p className="dash-eyebrow">BUSINESS OVERVIEW <span>•</span> MILESTONE 03</p><h1>Know what moves your business.</h1><p>Clear sales performance from your imported data, with every number tied to its source.</p></div><div className="dash-badge"><span className="live-dot"/> Deterministic analytics</div></div>
    {error && <div className="dash-alert" role="alert"><strong>Analytics unavailable</strong><span>{error}</span><button onClick={loadDashboard}>Retry</button></div>}

    <section className="filter-panel panel">
      <div className="filter-title"><div><span className="panel-icon">⌘</span><div><strong>Global filters</strong><small>Applied to every metric and chart</small></div></div><button className="reset-button" onClick={resetFilters}>Reset filters ↺</button></div>
      <div className="filter-grid">
        <label>Dataset<select value={datasetId} onChange={(e) => { setDatasetId(e.target.value); setStartDate(""); setEndDate(""); setCategory(""); setProduct(""); setRegion(""); }}><option value="">Select a dataset</option>{datasets.map((item) => <option key={item.id} value={item.id}>{item.filename}</option>)}</select></label>
        <label>From<input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
        <label>To<input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} /></label>
        <label>Category<select value={category} onChange={(e) => { setCategory(e.target.value); setProduct(""); }}><option value="">All categories</option>{options?.categories.map((value) => <option key={value}>{value}</option>)}</select></label>
        <label>Product<select value={product} onChange={(e) => setProduct(e.target.value)}><option value="">All products</option>{options?.products.map((value) => <option key={value}>{value}</option>)}</select></label>
        <label>Region<select value={region} onChange={(e) => setRegion(e.target.value)}><option value="">All regions</option>{options?.regions.map((value) => <option key={value}>{value}</option>)}</select></label>
      </div>
      <div className="filter-foot"><label className="checkbox-label"><input type="checkbox" checked={includeDuplicates} onChange={(e) => setIncludeDuplicates(e.target.checked)} /> Include exact duplicate rows <span>Duplicates are excluded by default. Repeated order IDs are not duplicates.</span></label><button className="apply-button" onClick={loadDashboard} disabled={busy || !datasetId}>{busy ? "Refreshing…" : "Apply filters"}<span>→</span></button></div>
    </section>

    {!datasets.length && !busy ? <section className="empty-dashboard panel"><span className="empty-orbit">◫</span><h2>Your overview starts with a dataset</h2><p>Import a sales CSV to see revenue, profit, products, regions and time trends.</p><a href="/datasets">Open datasets <span>→</span></a></section> : <>
      <div className="section-line"><div><h2>Performance snapshot</h2><p>Previous-period comparisons use the same duration and dimension filters.</p></div>{dashboard && <span className="row-chip">{dashboard.summary.row_count.toLocaleString()} included rows</span>}</div>
      <section className="kpi-grid">{metrics.map((metric) => {
        const comparison = metric.key ? dashboard?.previous_period?.metrics[metric.key] : undefined;
        const good = comparison?.change != null && comparison.change >= 0;
        return <article key={metric.label} className="kpi-card panel"><div className="kpi-top"><span>{metric.label}</span><i>{metric.icon}</i></div><strong className="kpi-value">{busy ? <span className="skeleton sk-value"/> : metric.value}</strong><div className="kpi-bottom"><span className="kpi-hint" title={metric.hint}>{metric.hint}</span>{comparison?.change_percent != null && <span className={`delta ${good ? "delta-up" : "delta-down"}`}>{good ? "↑" : "↓"} {number(Math.abs(comparison.change_percent * 100), 1)}%</span>}</div></article>;
      })}</section>

      <section className="chart-grid">
        <article className="panel chart-card chart-wide"><div className="chart-heading"><div><h3>Revenue, cost and profit</h3><p>Financial trends by period</p></div><select aria-label="Trend period" value={granularity} onChange={(e) => setGranularity(e.target.value)}><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select></div>
          <div className="chart-area">{busy ? <div className="chart-skeleton"/> : dashboard?.timeseries.items.length ? <ResponsiveContainer width="100%" height="100%"><AreaChart data={dashboard.timeseries.items} margin={{ top: 10, right: 7, left: 0, bottom: 0 }}><defs><linearGradient id="revFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#818cf8" stopOpacity={.25}/><stop offset="100%" stopColor="#818cf8" stopOpacity={0}/></linearGradient></defs><CartesianGrid stroke="#222d3c" strokeDasharray="3 5" vertical={false}/><XAxis dataKey="period" tick={{ fill: "#758196", fontSize: 10 }} axisLine={false} tickLine={false} minTickGap={26}/><YAxis tick={{ fill: "#758196", fontSize: 10 }} axisLine={false} tickLine={false} tickFormatter={(value) => `${settings.currency_code ?? ""} ${number(value / 1000, 0)}k`}/><Tooltip contentStyle={{ background: "#121a28", border: "1px solid #303b50", borderRadius: 10, color: "#e8edf7", fontSize: 12 }} formatter={(value: number, name: string) => [formatMoney(value), name]} labelStyle={{ color: "#aab3c2" }}/><Legend wrapperStyle={{ fontSize: 11, color: "#aab3c2" }}/><Area type="monotone" dataKey="revenue" name="Revenue" stroke="#818cf8" strokeWidth={2.3} fill="url(#revFill)" connectNulls/><Area type="monotone" dataKey="cost" name="Cost" stroke="#f0b95b" strokeWidth={1.7} fill="transparent" connectNulls/><Area type="monotone" dataKey="profit" name="Gross profit" stroke="#34d399" strokeWidth={2} fill="transparent" connectNulls/></AreaChart></ResponsiveContainer> : <div className="chart-empty">No dated valid rows match these filters.</div>}</div>
          <div className="chart-note">{dashboard?.summary.revenue_explanation}</div>
        </article>
        <article className="panel chart-card"><div className="chart-heading"><div><h3>Category contribution</h3><p>Revenue share across categories</p></div></div>
          <div className="chart-area chart-donut">{busy ? <div className="chart-skeleton"/> : dashboard?.breakdowns.category.length ? <ResponsiveContainer width="100%" height="100%"><PieChart><Pie data={dashboard.breakdowns.category} dataKey="revenue" nameKey="name" innerRadius="57%" outerRadius="78%" paddingAngle={3} stroke="none">{dashboard.breakdowns.category.map((_, index) => <Cell key={index} fill={chartColors[index % chartColors.length]}/>)}</Pie><Tooltip contentStyle={{ background: "#121a28", border: "1px solid #303b50", borderRadius: 10, color: "#e8edf7", fontSize: 12 }} formatter={(value: number) => formatMoney(value)}/><Legend layout="vertical" align="right" verticalAlign="middle" wrapperStyle={{ fontSize: 10, color: "#aab3c2", lineHeight: "22px" }}/></PieChart></ResponsiveContainer> : <div className="chart-empty">No category revenue available.</div>}</div>
          <div className="contribution-list">{dashboard?.breakdowns.category.slice(0, 4).map((item, index) => <div key={item.name}><i style={{ background: chartColors[index % chartColors.length] }}/><span>{item.name}</span><strong>{item.contribution_percent == null ? "—" : `${number(item.contribution_percent * 100, 1)}%`}</strong></div>)}</div>
        </article>
        <article className="panel chart-card"><div className="chart-heading"><div><h3>Regional performance</h3><p>Revenue by customer region</p></div></div><div className="chart-area chart-bar">{busy ? <div className="chart-skeleton"/> : dashboard?.breakdowns.region.length ? <ResponsiveContainer width="100%" height="100%"><BarChart data={dashboard.breakdowns.region.slice(0, 8)} layout="vertical" margin={{ left: 3, right: 16 }}><CartesianGrid stroke="#222d3c" horizontal={false}/><XAxis type="number" hide/><YAxis type="category" dataKey="name" width={92} tick={{ fill: "#a0aabd", fontSize: 10 }} axisLine={false} tickLine={false}/><Tooltip contentStyle={{ background: "#121a28", border: "1px solid #303b50", borderRadius: 10, color: "#e8edf7", fontSize: 12 }} formatter={(value: number) => formatMoney(value)}/><Bar dataKey="revenue" name="Revenue" fill="#818cf8" radius={[0, 5, 5, 0]} barSize={13}/></BarChart></ResponsiveContainer> : <div className="chart-empty">No region data available.</div>}</div></article>
        <article className="panel chart-card chart-quality"><div className="chart-heading"><div><h3>Data quality</h3><p>Rows retained for review; invalids omitted from analytics</p></div><span className={`quality-pill ${dashboard?.summary.excluded_rows ? "quality-warn" : ""}`}>{dashboard?.summary.excluded_rows ?? 0} excluded</span></div>
          <div className="quality-summary"><div><strong>{number(dashboard?.summary.row_count)}</strong><span>Included in analysis</span></div><div><strong className={dashboard?.summary.excluded_invalid_rows ? "text-red" : ""}>{number(dashboard?.summary.excluded_invalid_rows)}</strong><span>Invalid rows excluded</span></div><div><strong className={dashboard?.summary.excluded_duplicate_rows ? "text-amber" : ""}>{number(dashboard?.summary.excluded_duplicate_rows)}</strong><span>Duplicates excluded</span></div></div>
          <div className="quality-explain"><span>ⓘ</span><p>{dashboard?.summary.profit_explanation ?? "Loading validation details…"}{dashboard?.summary.rows_missing_dates ? ` ${dashboard.summary.rows_missing_dates} included rows have no usable date and do not appear in trends.` : ""}</p></div>
          <div className="setting-row"><label>Display currency<select value={settings.currency_code ?? ""} disabled={savingSettings || !datasetId} onChange={(e) => saveSettings({ ...settings, currency_code: e.target.value || null })}>{currencyChoices.map((code) => <option key={code} value={code}>{code || "Not set"}</option>)}</select></label><label>Cost basis<select value={settings.cost_basis ?? ""} disabled={savingSettings || !datasetId} onChange={(e) => saveSettings({ ...settings, cost_basis: (e.target.value || null) as Settings["cost_basis"] })}><option value="">Detect only from clear column name</option><option value="unit">Unit cost × quantity</option><option value="total">Total line cost</option></select></label></div>
          <small className="setting-caption">Currency is display-only; values are never converted. A manual cost basis confirms how your mapped cost field should be interpreted.</small>
        </article>
      </section>

      <section className="product-grid"><ProductTable title="Top products" caption="Highest revenue" items={dashboard?.products.top ?? []} formatMoney={formatMoney} busy={busy}/><ProductTable title="Needs attention" caption="Lowest revenue" items={dashboard?.products.bottom ?? []} formatMoney={formatMoney} busy={busy}/></section>
      {dashboard?.summary && <p className="disclosure-line">{dashboard.summary.order_explanation} {dashboard.summary.margin_explanation} {dashboard.summary.derived_revenue_rows.toLocaleString()} row(s) use derived revenue. {dashboard.summary.rows_missing_cost.toLocaleString()} row(s) lack usable cost.</p>}
    </>}
    <footer className="dashboard-footer"><span>INSIGHTPILOT AI</span><span>Local data · Explicit assumptions · AI not required</span></footer>
  </main>;
}

function ProductTable({ title, caption, items, formatMoney, busy }: { title: string; caption: string; items: Item[]; formatMoney: (value: number | null | undefined) => string; busy: boolean }) {
  return <article className="panel product-card"><div className="product-heading"><div><h3>{title}</h3><p>{caption}</p></div><span>PRODUCT PERFORMANCE</span></div>{busy ? <div className="table-skeleton"/> : items.length ? <div className="dash-table-wrap"><table className="dash-table"><thead><tr><th>Product</th><th>Revenue</th><th>Profit</th><th>Units</th></tr></thead><tbody>{items.map((item, index) => <tr key={item.name}><td><span className="rank">{String(index + 1).padStart(2, "0")}</span>{item.name}</td><td>{formatMoney(item.revenue)}</td><td className={item.profit != null && item.profit < 0 ? "text-red" : ""}>{formatMoney(item.profit)}</td><td>{number(item.quantity)}</td></tr>)}</tbody></table></div> : <div className="chart-empty table-empty">No product performance to show.</div>}</article>;
}
