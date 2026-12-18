"use client";

import type { BusinessInsight } from "../../lib/insights";
import { formatCount, formatMetricChange, formatMetricValue, formatRuleValue } from "../../lib/insights";

export default function InsightEvidenceDetails({ insight, currencyCode }: { insight: BusinessInsight; currencyCode: string | null }) {
  return <details className="insight-details">
    <summary>Evidence, rule and limitations <span>{insight.supporting_metrics.length} metrics</span></summary>
    <div className="insight-evidence-content">
      <p className="insight-explanation">{insight.explanation}</p>
      <div className="insight-evidence-wrap">
        <table className="insight-evidence"><thead><tr><th>Metric</th><th>Current</th><th>Previous</th><th>Change</th></tr></thead>
          <tbody>{insight.supporting_metrics.map((metric) => <tr key={metric.key}>
            <th scope="row">{metric.label}<small>{formatCount(metric.observation_count)} observations</small></th>
            <td>{formatMetricValue(metric.current_value, metric.unit, currencyCode)}</td>
            <td>{metric.previous_value === null ? "Unavailable" : formatMetricValue(metric.previous_value, metric.unit, currencyCode)}</td>
            <td>{metric.change !== null ? formatMetricChange(metric.change, metric.change_unit, currencyCode) : metric.change_percent !== null ? formatMetricChange(metric.change_percent, "percent") : "Unavailable"}</td>
          </tr>)}</tbody>
        </table>
      </div>
      {insight.comparison_period && <p className="insight-period">Current {insight.comparison_period.current_start} – {insight.comparison_period.current_end} · Previous {insight.comparison_period.previous_start} – {insight.comparison_period.previous_end}</p>}
      <div className="insight-rule"><code>{insight.rule_id}</code><p>{insight.triggering_rule.summary}</p>
        <dl><div><dt>Observed</dt><dd>{formatRuleValue(insight, insight.triggering_rule.observed_value)}</dd></div>
          <div><dt>Condition</dt><dd>{insight.triggering_rule.operator}</dd></div>
          <div><dt>Threshold</dt><dd>{formatRuleValue(insight, insight.triggering_rule.threshold)}</dd></div></dl>
      </div>
      <div className="insight-limitations"><span>Data limitations</span>{insight.data_limitations.length
        ? <ul>{insight.data_limitations.map((item) => <li key={item}>{item}</li>)}</ul>
        : <p>No additional limitations reported by this rule.</p>}</div>
    </div>
  </details>;
}
