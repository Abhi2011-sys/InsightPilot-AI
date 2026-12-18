"use client";

import type { BusinessInsight, InsightMetric } from "../../lib/insights";
import { formatCount, formatMetricChange, formatMetricValue } from "../../lib/insights";
import InsightEvidenceDetails from "./InsightEvidenceDetails";

function categoryLabel(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function displayChange(metric: InsightMetric, currencyCode: string | null) {
  const unit = metric.change_unit ?? (metric.unit === "percent" ? null : metric.unit);
  return formatMetricChange(metric.change, unit, currencyCode);
}

export default function InsightCard({ insight, currencyCode, showAction = true }: { insight: BusinessInsight; currencyCode: string | null; showAction?: boolean }) {
  const primary = insight.supporting_metrics[0];

  return <article className={`insight-card panel severity-${insight.severity}`} aria-labelledby={`title-${insight.insight_id}`}>
    <div className="insight-card-top">
      <div className="insight-tags">
        <span className={`severity-badge severity-badge-${insight.severity}`}>{insight.severity}</span>
        <span className="insight-category">{categoryLabel(insight.category)}</span>
      </div>
      <span className="insight-observations">{formatCount(insight.observation_count)} observations</span>
    </div>
    <h3 id={`title-${insight.insight_id}`}>{insight.title}</h3>

    {primary && <div className="insight-primary-metric">
      <span>{primary.label}</span>
      <strong>{formatMetricValue(primary.current_value, primary.unit, currencyCode)}</strong>
      {primary.previous_value !== null && <span className="insight-previous">Previous: {formatMetricValue(primary.previous_value, primary.unit, currencyCode)}</span>}
      {primary.change !== null && <span className="insight-delta">Change: {displayChange(primary, currencyCode)}</span>}
      {primary.change_percent !== null && <span className="insight-delta">Change: {formatMetricChange(primary.change_percent, "percent")}</span>}
    </div>}

    {insight.comparison_period && <p className="insight-period">
      <span>Comparison</span> {insight.comparison_period.current_start} – {insight.comparison_period.current_end}
      <span className="period-divider">vs</span> {insight.comparison_period.previous_start} – {insight.comparison_period.previous_end}
    </p>}
    {showAction && <div className="insight-action"><span>Recommended action</span><p>{insight.recommended_action}</p></div>}
    <InsightEvidenceDetails insight={insight} currencyCode={currencyCode} />
  </article>;
}
