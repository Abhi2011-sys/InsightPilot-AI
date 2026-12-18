import type { AnalyticsFilters } from "../app/components/AnalyticsFilterContext";

export const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export type DatasetOption = { id: string; filename: string; record_count: number; validation_status: string };
export type FilterOptions = {
  dataset_id: string; categories: string[]; products: string[]; regions: string[];
  min_date: string | null; max_date: string | null; record_count: number;
};
export type InsightMetric = {
  key: string; label: string; current_value: string | number | null; previous_value: string | number | null;
  change: string | number | null; change_percent: string | null;
  unit: "currency" | "percent" | "percentage_points" | "count" | "units" | "share";
  change_unit: "currency" | "percent" | "percentage_points" | "count" | "units" | "share" | null;
  observation_count: number;
};
export type BusinessInsight = {
  insight_id: string; rule_id: string; title: string;
  category: "revenue" | "profitability" | "product" | "concentration" | "category" | "regional" | "customer_value" | "data_quality";
  severity: "info" | "opportunity" | "warning" | "high";
  supporting_metrics: InsightMetric[];
  comparison_period: { current_start: string; current_end: string; previous_start: string; previous_end: string } | null;
  observation_count: number;
  triggering_rule: { threshold: string | number; operator: string; observed_value: string | number; summary: string };
  explanation: string; recommended_action: string; data_limitations: string[];
};
export type InsightsResponse = {
  dataset_id: string; currency_code: string | null; applied_filters: Record<string, string | boolean | null>;
  data_exclusions: Record<string, number>; insight_counts: Record<string, number>;
  suppression_reasons: { rule_id: string; reason: string }[]; insights: BusinessInsight[];
};

export async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status}).`);
  }
  return body as T;
}

export function buildAnalyticsQuery(filters: AnalyticsFilters) {
  const query = new URLSearchParams({ include_duplicates: String(filters.includeDuplicates) });
  if (filters.startDate) query.set("start_date", filters.startDate);
  if (filters.endDate) query.set("end_date", filters.endDate);
  if (filters.category) query.set("category", filters.category);
  if (filters.product) query.set("product", filters.product);
  if (filters.region) query.set("region", filters.region);
  return query;
}

function expandDecimal(value: string | number): string {
  const raw = String(value);
  const match = raw.match(/^([+-]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/);
  if (!match) return raw;
  const sign = match[1];
  const digits = match[2] + (match[3] ?? "");
  const point = match[2].length + Number(match[4] ?? 0);
  if (point <= 0) return `${sign}0.${"0".repeat(-point)}${digits}`;
  if (point >= digits.length) return `${sign}${digits}${"0".repeat(point - digits.length)}`;
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

function shiftDecimal(value: string, places: number): string {
  const expanded = expandDecimal(value);
  const match = expanded.match(/^([+-]?)(\d+)(?:\.(\d*))?$/);
  if (!match) return expanded;
  const sign = match[1];
  const digits = match[2] + (match[3] ?? "");
  const point = match[2].length + places;
  if (point <= 0) return `${sign}0.${"0".repeat(-point)}${digits}`;
  if (point >= digits.length) return `${sign}${digits}${"0".repeat(point - digits.length)}`;
  return `${sign}${digits.slice(0, point)}.${digits.slice(point)}`;
}

function groupInteger(integer: string, indian = false) {
  if (integer.length <= 3) return integer;
  if (!indian) return integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const tail = integer.slice(-3);
  let head = integer.slice(0, -3);
  const groups: string[] = [];
  while (head.length > 2) { groups.unshift(head.slice(-2)); head = head.slice(0, -2); }
  if (head) groups.unshift(head);
  return `${groups.join(",")},${tail}`;
}

/** Decimal-safe half-up rounding; financial values never pass through Number. */
export function roundDecimalString(value: string | number, places = 2): string {
  const expanded = expandDecimal(String(value));
  const match = expanded.match(/^([+-]?)(\d+)(?:\.(\d*))?$/);
  if (!match) return String(value);
  const sign = match[1];
  let integer = match[2].replace(/^0+(?=\d)/, "");
  const fraction = match[3] ?? "";
  const kept = fraction.slice(0, places).padEnd(places, "0").split("");
  if ((fraction[places] ?? "0") >= "5") {
    let index = kept.length - 1;
    while (index >= 0 && kept[index] === "9") { kept[index] = "0"; index -= 1; }
    if (index >= 0) kept[index] = String(Number(kept[index]) + 1);
    else {
      const digits = integer.split("");
      index = digits.length - 1;
      while (index >= 0 && digits[index] === "9") { digits[index] = "0"; index -= 1; }
      if (index >= 0) digits[index] = String(Number(digits[index]) + 1);
      else digits.unshift("1");
      integer = digits.join("");
    }
  }
  const roundedFraction = kept.join("");
  const isZero = integer === "0" && (!roundedFraction || /^0+$/.test(roundedFraction));
  return `${sign === "-" && !isZero ? sign : ""}${integer}${places ? `.${roundedFraction}` : ""}`;
}

export function formatExactNumber(value: string | number | null): string {
  if (value === null) return "Unavailable";
  return roundDecimalString(value, 2);
}

const currencySymbols: Record<string, { symbol: string; indianGrouping?: boolean }> = {
  INR: { symbol: "₹", indianGrouping: true }, USD: { symbol: "$" }, EUR: { symbol: "€" },
  GBP: { symbol: "£" }, JPY: { symbol: "¥" }, CNY: { symbol: "¥" }, CAD: { symbol: "CA$" },
  AUD: { symbol: "A$" }, SGD: { symbol: "S$" }, NZD: { symbol: "NZ$" },
};

export function formatCurrency(value: string | number | null, currencyCode?: string | null) {
  if (value === null) return "Unavailable";
  const rounded = roundDecimalString(value, 2);
  const match = rounded.match(/^([+-]?)(\d+)\.(\d{2})$/);
  if (!match) return currencyCode ? `${currencyCode.toUpperCase()} ${rounded}` : rounded;
  const code = currencyCode?.toUpperCase() ?? "";
  const symbol = currencySymbols[code];
  const amount = `${match[1]}${groupInteger(match[2], symbol?.indianGrouping)}.${match[3]}`;
  return symbol ? `${symbol.symbol}${amount}` : code ? `${code} ${amount}` : amount;
}

export function formatPercent(value: string | number | null) {
  if (value === null) return "Unavailable";
  return `${roundDecimalString(shiftDecimal(String(value), 2), 2)}%`;
}

export function formatCount(value: string | number | null) {
  if (value === null) return "Unavailable";
  const rounded = roundDecimalString(value, 0);
  const match = rounded.match(/^([+-]?)(\d+)$/);
  return match ? `${match[1]}${groupInteger(match[2])}` : rounded;
}

export function formatMetricValue(value: string | number | null, unit: InsightMetric["unit"], currencyCode?: string | null) {
  if (value === null) return "Unavailable";
  if (unit === "percent" || unit === "share") return formatPercent(value);
  if (unit === "currency") return formatCurrency(value, currencyCode);
  if (unit === "count" || unit === "units") return formatCount(value);
  if (unit === "percentage_points") return `${roundDecimalString(value, 2)} pp`;
  return formatExactNumber(value);
}

export function formatMetricChange(value: string | number | null, unit: InsightMetric["change_unit"], currencyCode?: string | null) {
  if (value === null || unit === null) return "Unavailable";
  if (unit === "percent" || unit === "share") return formatPercent(value);
  if (unit === "percentage_points") return `${roundDecimalString(value, 2)} pp`;
  if (unit === "currency") return formatCurrency(value, currencyCode);
  if (unit === "count" || unit === "units") return formatCount(value);
  return formatExactNumber(value);
}

export function formatRuleValue(insight: BusinessInsight, value: string | number) {
  if (insight.rule_id === "margin_deterioration") return `${roundDecimalString(value, 2)} pp`;
  if (["product_low_margin", "product_high_margin", "product_revenue_concentration", "data_quality_warning_rate", "revenue_change", "gross_profit_decline", "category_revenue_decline", "regional_revenue_growth", "average_order_value_change"].includes(insight.rule_id)) {
    return formatPercent(value);
  }
  return formatExactNumber(value);
}
