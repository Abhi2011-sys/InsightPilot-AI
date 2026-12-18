import type { BusinessInsight, InsightsResponse } from "./insights";

const severityOrder: Record<BusinessInsight["severity"], number> = {
  high: 0, warning: 1, opportunity: 2, info: 3,
};

function decimalParts(value: string | number | null) {
  if (value === null) return null;
  const match = String(value).match(/^([+-]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/);
  if (!match) return null;
  const digits = match[2] + (match[3] ?? "");
  const point = match[2].length + Number(match[4] ?? 0);
  const integer = (point <= 0 ? "0" : point >= digits.length ? `${digits}${"0".repeat(point - digits.length)}` : digits.slice(0, point)).replace(/^0+(?=\d)/, "");
  const fraction = point <= 0 ? `${"0".repeat(-point)}${digits}` : point >= digits.length ? "" : digits.slice(point);
  const isZero = integer === "0" && !/[1-9]/.test(fraction);
  return { sign: match[1] === "-" && !isZero ? -1 : 1, integer, fraction };
}

/** Compare decimal strings exactly; financial ranking does not use rounded UI values. */
export function compareDecimal(a: string | number | null, b: string | number | null) {
  const left = decimalParts(a);
  const right = decimalParts(b);
  if (!left || !right) return left ? 1 : right ? -1 : 0;
  if (left.sign !== right.sign) return left.sign > right.sign ? 1 : -1;
  const integerOrder = left.integer.length === right.integer.length
    ? left.integer.localeCompare(right.integer)
    : left.integer.length > right.integer.length ? 1 : -1;
  const length = Math.max(left.fraction.length, right.fraction.length);
  const fractionOrder = left.fraction.padEnd(length, "0").localeCompare(right.fraction.padEnd(length, "0"));
  const magnitudeOrder = integerOrder || fractionOrder;
  return left.sign < 0 ? -magnitudeOrder : magnitudeOrder;
}

function metric(insight: BusinessInsight, key: string) {
  return insight.supporting_metrics.find((item) => item.key === key)?.current_value ?? null;
}

function compareMetricDescending(a: BusinessInsight, b: BusinessInsight, key: string) {
  return compareDecimal(metric(b, key), metric(a, key));
}

function lexical(a: string, b: string) {
  const left = a.toLocaleLowerCase("en-US");
  const right = b.toLocaleLowerCase("en-US");
  return left < right ? -1 : left > right ? 1 : a < b ? -1 : a > b ? 1 : 0;
}

export function rankInsights(insights: BusinessInsight[]) {
  return [...insights].sort((a, b) => {
    const severity = severityOrder[a.severity] - severityOrder[b.severity];
    if (severity) return severity;
    const profit = compareMetricDescending(a, b, "gross_profit");
    if (profit) return profit;
    const revenue = compareMetricDescending(a, b, "revenue");
    if (revenue) return revenue;
    const margin = compareMetricDescending(a, b, "gross_margin");
    if (margin) return margin;
    const observed = compareDecimal(b.triggering_rule.observed_value, a.triggering_rule.observed_value);
    if (observed) return observed;
    return lexical(a.title, b.title) || lexical(a.rule_id, b.rule_id) || lexical(a.insight_id, b.insight_id);
  });
}

export function selectVisibleInsights(insights: BusinessInsight[], showAll: boolean) {
  const ranked = rankInsights(insights);
  if (showAll) return ranked;
  let opportunityCount = 0;
  return ranked.filter((insight) => {
    if (insight.severity !== "opportunity") return true;
    opportunityCount += 1;
    return opportunityCount <= 5;
  });
}

export type InsightGroup = {
  key: string;
  category: BusinessInsight["category"];
  severity: BusinessInsight["severity"];
  ruleId: string;
  recommendation: string;
  insights: BusinessInsight[];
};

export function groupInsights(insights: BusinessInsight[]): InsightGroup[] {
  const groups = new Map<string, InsightGroup>();
  for (const insight of rankInsights(insights)) {
    const key = [insight.rule_id, insight.category, insight.severity, insight.recommended_action].join("|");
    const existing = groups.get(key);
    if (existing) existing.insights.push(insight);
    else groups.set(key, {
      key, category: insight.category, severity: insight.severity, ruleId: insight.rule_id,
      recommendation: insight.recommended_action, insights: [insight],
    });
  }
  return [...groups.values()];
}

export function executiveSummary(response: InsightsResponse) {
  const { high = 0, warning = 0, opportunity = 0, info = 0, total = 0 } = response.insight_counts;
  if (total === 0) {
    return response.suppression_reasons.length
      ? `No material insights were triggered. ${response.suppression_reasons.length} rules were suppressed because their data requirements were not met.`
      : "No material insights were triggered for these filters.";
  }
  const statusParts = [
    ...(high ? [`${high} high-priority ${high === 1 ? "risk" : "risks"}`] : []),
    ...(warning ? [`${warning} ${warning === 1 ? "warning" : "warnings"}`] : []),
    ...(opportunity ? [`${opportunity} ${opportunity === 1 ? "opportunity" : "opportunities"}`] : []),
    ...(info ? [`${info} informational ${info === 1 ? "insight" : "insights"}`] : []),
  ].join(", ");
  const noRiskWarning = high === 0 && warning === 0 ? " No high-priority risks or warnings were returned for these filters." : "";
  const hasHighMarginOpportunity = response.insights.some((insight) => insight.rule_id === "product_high_margin");
  const ranking = opportunity ? " Opportunities are ranked by gross profit contribution, then revenue and gross margin where available." : "";
  const marginLimit = hasHighMarginOpportunity ? " A high gross margin alone does not establish demand or growth potential." : "";
  return `${total} material insight${total === 1 ? "" : "s"}: ${statusParts}.${noRiskWarning}${ranking}${marginLimit}`;
}
