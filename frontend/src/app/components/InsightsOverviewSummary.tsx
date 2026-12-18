"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAnalyticsFilters } from "./AnalyticsFilterContext";
import InsightCountCards from "./InsightCountCards";
import type { InsightsResponse } from "../../lib/insights";
import { API, buildAnalyticsQuery, getJson } from "../../lib/insights";

export default function InsightsOverviewSummary() {
  const filters = useAnalyticsFilters();
  const [response, setResponse] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retryKey, setRetryKey] = useState(0);

  const query = buildAnalyticsQuery(filters).toString();
  const load = useCallback(async (signal: AbortSignal) => {
    if (!filters.datasetId) { setResponse(null); setLoading(false); return; }
    setLoading(true); setError("");
    try {
      const data = await getJson<InsightsResponse>(`${API}/api/analytics/${encodeURIComponent(filters.datasetId)}/insights?${query}`, { signal });
      if (!signal.aborted) setResponse(data);
    } catch (reason) {
      if (!signal.aborted) setError(reason instanceof Error ? reason.message : "Could not load business insights.");
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [filters.datasetId, query]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, retryKey]);

  return <section className="overview-insights panel" aria-labelledby="overview-insights-title">
    <div className="overview-insights-head"><div><p className="dash-eyebrow">DETERMINISTIC RULES</p><h2 id="overview-insights-title">Business insights</h2><p>Evidence-based observations for the active dataset and filters.</p></div>
      <Link href="/insights" className="insight-view-all">View all insights <span aria-hidden="true">→</span></Link>
    </div>
    <InsightCountCards response={response} loading={loading} />
    {error ? <div className="insight-inline-error" role="alert"><span>{error}</span><button type="button" onClick={() => setRetryKey((key) => key + 1)}>Retry</button></div> : null}
    {!loading && !error && response && response.insights.length > 0 && <ul className="overview-insight-list">
      {response.insights.slice(0, 3).map((insight) => <li key={insight.insight_id}>
        <span className={`severity-dot severity-dot-${insight.severity}`} aria-label={insight.severity} />
        <span>{insight.title}</span><small>{insight.category.replaceAll("_", " ")}</small>
      </li>)}
    </ul>}
    {!loading && !error && response?.insights.length === 0 && <p className="overview-insight-empty">No material insights for these filters.{response.suppression_reasons[0] ? ` ${response.suppression_reasons[0].reason}` : ""}</p>}
  </section>;
}
