import type { InsightsResponse } from "../../lib/insights";

const summaryItems = [
  { key: "total", label: "Total insights", icon: "✦" },
  { key: "high", label: "High priority", icon: "!" },
  { key: "warning", label: "Warnings", icon: "△" },
  { key: "opportunity", label: "Opportunities", icon: "↗" },
] as const;

export default function InsightCountCards({ response, loading }: { response: InsightsResponse | null; loading: boolean }) {
  return <section className="insight-count-grid" aria-label="Business insight totals" aria-busy={loading}>
    {summaryItems.map((item) => <article className="insight-count-card panel" key={item.key}>
      <div><span>{item.label}</span><i aria-hidden="true">{item.icon}</i></div>
      <strong>{loading ? <span className="skeleton insight-count-skeleton" aria-label="Loading" /> : (response?.insight_counts[item.key] ?? 0).toLocaleString()}</strong>
    </article>)}
  </section>;
}
