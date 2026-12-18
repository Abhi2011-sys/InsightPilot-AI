"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import AnalyticsFilterPanel from "../components/AnalyticsFilterPanel";
import { useAnalyticsFilters } from "../components/AnalyticsFilterContext";
import InsightGroupCard from "../components/InsightGroupCard";
import InsightCountCards from "../components/InsightCountCards";
import type { BusinessInsight, DatasetOption, FilterOptions, InsightsResponse } from "../../lib/insights";
import { API, buildAnalyticsQuery, getJson } from "../../lib/insights";
import { executiveSummary, groupInsights, selectVisibleInsights } from "../../lib/insightPresentation";

function humanize(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export default function BusinessInsightsPage() {
  const filters = useAnalyticsFilters();
  const { datasetId, setDatasetId, startDate, endDate, category, product, region, includeDuplicates } = filters;
  const [datasets, setDatasets] = useState<DatasetOption[]>([]);
  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [response, setResponse] = useState<InsightsResponse | null>(null);
  const [datasetsReady, setDatasetsReady] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [showAll, setShowAll] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setDatasetsReady(false);
    getJson<{ items: DatasetOption[] }>(`${API}/api/datasets`, { signal: controller.signal })
      .then(({ items }) => {
        if (controller.signal.aborted) return;
        setDatasets(items);
        if (!datasetId && items[0]) setDatasetId(items[0].id);
      })
      .catch((reason: unknown) => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not load datasets."); })
      .finally(() => { if (!controller.signal.aborted) setDatasetsReady(true); });
    return () => controller.abort();
  }, [retryKey, datasetId, setDatasetId]);

  useEffect(() => {
    if (!datasetId) { setOptions(null); return; }
    const controller = new AbortController();
    getJson<FilterOptions>(`${API}/api/analytics/${encodeURIComponent(datasetId)}/filters`, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setOptions(data); })
      .catch((reason: unknown) => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Could not load filter options."); });
    return () => controller.abort();
  }, [datasetId, retryKey]);

  const query = buildAnalyticsQuery({ datasetId, startDate, endDate, category, product, region, includeDuplicates }).toString();
  const loadInsights = useCallback(async (signal: AbortSignal) => {
    if (!datasetId) { setResponse(null); setLoading(false); setError(""); return; }
    setLoading(true); setError("");
    try {
      const result = await getJson<InsightsResponse>(
        `${API}/api/analytics/${encodeURIComponent(datasetId)}/insights?${query}`,
        { signal },
      );
      if (!signal.aborted) setResponse(result);
    } catch (reason) {
      if (!signal.aborted) {
        setResponse(null);
        setError(reason instanceof Error ? reason.message : "Could not load business insights.");
      }
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [datasetId, query]);

  useEffect(() => {
    const controller = new AbortController();
    void loadInsights(controller.signal);
    return () => controller.abort();
  }, [loadInsights, retryKey]);

  const categories = useMemo<BusinessInsight["category"][]>(() => [...new Set((response?.insights ?? []).map((item) => item.category))].sort(), [response]);
  const severities = useMemo(() => Object.keys(response?.insight_counts ?? {}).filter((key) => key !== "total"), [response]);
  useEffect(() => { if (categoryFilter && !categories.some((category) => category === categoryFilter)) setCategoryFilter(""); }, [categories, categoryFilter]);
  useEffect(() => { setShowAll(false); }, [datasetId, startDate, endDate, category, product, region, includeDuplicates]);
  const matchingInsights = useMemo(() => (response?.insights ?? []).filter((insight) =>
    (!categoryFilter || insight.category === categoryFilter) && (!severityFilter || insight.severity === severityFilter)),
  [response, categoryFilter, severityFilter]);
  const visibleInsights = useMemo(() => selectVisibleInsights(matchingInsights, showAll), [matchingInsights, showAll]);
  const insightGroups = useMemo(() => groupInsights(visibleInsights), [visibleInsights]);
  const hiddenOpportunityCount = Math.max(0, matchingInsights.filter((insight) => insight.severity === "opportunity").length - visibleInsights.filter((insight) => insight.severity === "opportunity").length);

  const dataWarnings = response?.insights.filter((insight) => insight.category === "data_quality") ?? [];
  const retry = () => setRetryKey((key) => key + 1);

  return <main className="dashboard-page insights-page">
    <div className="dash-heading"><div><p className="dash-eyebrow">BUSINESS INTELLIGENCE <span>•</span> MILESTONE 04</p>
      <h1>Business insights</h1><p>Deterministic recommendations grounded in your selected dataset and analytics filters.</p></div>
      <div className="dash-badge"><span className="live-dot"/> Explainable rules · no AI required</div>
    </div>

    <AnalyticsFilterPanel datasets={datasets} options={options} busy={loading || !datasetsReady} onApply={retry}
      description="Matches the Overview dashboard filters" />

    {error && <div className="dash-alert" role="alert"><strong>Insights unavailable</strong><span>{error}</span>
      <button type="button" onClick={retry}>Retry</button></div>}

    {!datasetsReady && <div className="insights-loading" role="status" aria-live="polite"><span className="chart-skeleton"/><span>Loading your datasets…</span></div>}
    {datasetsReady && datasets.length === 0 && !error && <section className="insight-empty panel">
      <span className="empty-orbit" aria-hidden="true">✦</span><h2>Start with a sales dataset</h2>
      <p>Import a CSV to generate explainable business insights from your records.</p><Link href="/datasets">Open datasets <span aria-hidden="true">→</span></Link>
    </section>}

    {datasetsReady && datasets.length > 0 && <>
      <div className="insights-section-heading"><div><h2>Insight summary</h2><p>Counts are returned by the backend for the selected filters.</p></div>
        {response && <span className="row-chip">{response.data_exclusions.included_rows.toLocaleString()} included rows</span>}
      </div>
      <InsightCountCards response={response} loading={loading} />

      {response && !loading && !error && <section className="insight-executive-summary panel" aria-live="polite">
        <span className="executive-summary-label">Executive summary</span><p>{executiveSummary(response)}</p>
      </section>}

      {dataWarnings.length > 0 && <aside className="insight-quality-alert" role="status">
        <strong>Data-quality warning</strong><span>{dataWarnings.length} warning insight{dataWarnings.length === 1 ? "" : "s"} from the API. Review exclusions and affected rows before relying on impacted metrics.</span>
      </aside>}

      <div className="insight-list-toolbar">
        <div><h2>Recommendations</h2><p>{loading ? "Refreshing for the active filters…" : `${visibleInsights.length.toLocaleString()} of ${matchingInsights.length.toLocaleString()} matching insights shown · priority order`}</p></div>
        <div className="insight-local-filters">
          <label>Insight category<select aria-label="Filter insights by category" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}>
            <option value="">All categories</option>{categories.map((category) => <option key={category} value={category}>{humanize(category)}</option>)}
          </select></label>
          <label>Severity<select aria-label="Filter insights by severity" value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value)}>
            <option value="">All severities</option>{severities.map((severity) => <option key={severity} value={severity}>{humanize(severity)}</option>)}
          </select></label>
          {(categoryFilter || severityFilter) && <button type="button" className="reset-button" onClick={() => { setCategoryFilter(""); setSeverityFilter(""); }}>Clear list filters</button>}
        </div>
      </div>

      {loading ? <section className="insight-card-grid" aria-label="Loading insights" aria-busy="true">
        {Array.from({ length: 3 }, (_, index) => <div className="panel insight-skeleton-card" key={index}><span className="skeleton"/><span className="skeleton"/><span className="skeleton"/></div>)}
      </section> : !error && response && response.insights.length === 0 ? <section className="insight-empty panel">
        <span className="empty-orbit" aria-hidden="true">⌕</span><h2>No material insights for this selection</h2>
        <p>The active data did not meet the configured business-rule thresholds.</p>
        {response.suppression_reasons.length > 0 && <details className="suppression-details"><summary>Why some rules were suppressed ({response.suppression_reasons.length})</summary>
          <ul>{response.suppression_reasons.map((item) => <li key={`${item.rule_id}-${item.reason}`}><strong>{item.rule_id}:</strong> {item.reason}</li>)}</ul>
        </details>}
      </section> : !error && response && visibleInsights.length === 0 ? <section className="insight-empty panel"><h2>No insights match these list filters</h2><p>Clear the category or severity selection to see the full API result.</p></section> : !error && response ? <>
        <section className="insight-group-grid" aria-label="Grouped business insights">
          {insightGroups.map((group) => <InsightGroupCard key={group.key} group={group} currencyCode={response.currency_code} />)}
        </section>
        {!showAll && hiddenOpportunityCount > 0 && <button type="button" className="show-all-insights" onClick={() => setShowAll(true)}>Show all insights ({matchingInsights.length.toLocaleString()}) <span>+{hiddenOpportunityCount} opportunities</span></button>}
        {showAll && matchingInsights.length > 5 && <button type="button" className="show-all-insights" onClick={() => setShowAll(false)}>Show priority insights</button>}
        {response.suppression_reasons.length > 0 && <details className="suppression-details panel"><summary>Insufficient-data explanations ({response.suppression_reasons.length})</summary>
          <ul>{response.suppression_reasons.map((item) => <li key={`${item.rule_id}-${item.reason}`}><strong>{item.rule_id}:</strong> {item.reason}</li>)}</ul>
        </details>}
      </> : null}
    </>}

    <footer className="dashboard-footer"><span>INSIGHTPILOT AI</span><span>Metrics and recommendations come from deterministic backend rules.</span></footer>
  </main>;
}
