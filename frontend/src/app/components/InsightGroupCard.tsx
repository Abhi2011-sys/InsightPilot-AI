"use client";

import type { BusinessInsight } from "../../lib/insights";
import { formatCount, formatMetricValue } from "../../lib/insights";
import type { InsightGroup } from "../../lib/insightPresentation";
import InsightEvidenceDetails from "./InsightEvidenceDetails";

function label(value: string) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function metric(insight: BusinessInsight, key: string) {
  return insight.supporting_metrics.find((item) => item.key === key) ?? null;
}

function groupTitle(group: InsightGroup) {
  const names: Record<string, string> = {
    product_high_margin: "High-margin products",
    product_low_margin: "Low-margin products",
    regional_revenue_growth: "Regional growth opportunities",
    category_revenue_decline: "Underperforming categories",
    revenue_change: "Revenue movement",
    gross_profit_decline: "Gross profit changes",
    margin_deterioration: "Gross margin changes",
    average_order_value_change: "Average order value changes",
    product_revenue_concentration: "Revenue concentration",
    data_quality_warning_rate: "Data quality warnings",
  };
  return names[group.ruleId] ?? label(group.ruleId);
}

function productName(insight: BusinessInsight) {
  return insight.title.replace(/^(High|Low) gross margin:\s*/i, "");
}

function ProductComparison({ group, currencyCode }: { group: InsightGroup; currencyCode: string | null }) {
  return <div className="product-opportunity-table-wrap"><table className="product-opportunity-table">
    <thead><tr><th>Product</th><th>Revenue</th><th>Gross profit</th><th>Gross margin</th><th>Observations</th><th>Evidence</th></tr></thead>
    <tbody>{group.insights.map((insight) => {
      const revenue = metric(insight, "revenue");
      const profit = metric(insight, "gross_profit");
      const margin = metric(insight, "gross_margin");
      return <tr key={insight.insight_id}>
        <th scope="row">{productName(insight)}</th>
        <td>{formatMetricValue(revenue?.current_value ?? null, revenue?.unit ?? "currency", currencyCode)}</td>
        <td>{formatMetricValue(profit?.current_value ?? null, profit?.unit ?? "currency", currencyCode)}</td>
        <td>{formatMetricValue(margin?.current_value ?? null, margin?.unit ?? "percent", currencyCode)}</td>
        <td>{formatCount(insight.observation_count)}</td>
        <td><InsightEvidenceDetails insight={insight} currencyCode={currencyCode} /></td>
      </tr>;
    })}</tbody>
  </table></div>;
}

export default function InsightGroupCard({ group, currencyCode }: { group: InsightGroup; currencyCode: string | null }) {
  const productMetricsAvailable = group.category === "product" && group.insights.every((insight) =>
    insight.supporting_metrics.some((item) => item.key === "revenue")
    && insight.supporting_metrics.some((item) => item.key === "gross_profit")
    && insight.supporting_metrics.some((item) => item.key === "gross_margin"));

  return <article className={`insight-group panel severity-${group.severity}`}>
    <header className="insight-group-heading">
      <div><div className="insight-tags"><span className={`severity-badge severity-badge-${group.severity}`}>{label(group.severity)}</span><span className="insight-category">{label(group.category)}</span></div>
        <h3>{groupTitle(group)}</h3><p>{formatCount(group.insights.length)} related insight{group.insights.length === 1 ? "" : "s"} · rule <code>{group.ruleId}</code></p>
      </div>
    </header>
    <div className="insight-group-action"><span>Shared recommended action</span><p>{group.recommendation}</p></div>
    {group.ruleId === "product_high_margin" && <p className="margin-opportunity-caveat">A high gross margin describes profitability in this dataset; it does not establish product demand or growth potential.</p>}
    {productMetricsAvailable ? <ProductComparison group={group} currencyCode={currencyCode} /> : <div className="insight-group-items">
      {group.insights.map((insight) => {
        const primary = insight.supporting_metrics[0];
        return <section className="insight-group-item" key={insight.insight_id}>
          <div className="insight-group-item-heading"><div><h4>{insight.title}</h4><span>{formatCount(insight.observation_count)} observations</span></div>
            {primary && <strong>{formatMetricValue(primary.current_value, primary.unit, currencyCode)}</strong>}
          </div>
          <p>{insight.explanation}</p><InsightEvidenceDetails insight={insight} currencyCode={currencyCode} />
        </section>;
      })}
    </div>}
  </article>;
}
