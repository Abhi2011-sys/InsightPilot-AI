const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const ts = require("typescript");

function loadTypeScript(relativePath) {
  const file = path.resolve(__dirname, "src/lib", relativePath);
  const source = fs.readFileSync(file, "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  const module = { exports: {} };
  vm.runInNewContext(compiled, { module, exports: module.exports, process });
  return module.exports;
}

const formatting = loadTypeScript("insights.ts");
const presentation = loadTypeScript("insightPresentation.ts");

function insight({ id, severity = "opportunity", rule = "product_high_margin", title = id, profit = null, revenue = null, margin = null, action = "Review the product." }) {
  const metrics = [];
  if (profit !== null) metrics.push({ key: "gross_profit", current_value: profit });
  if (revenue !== null) metrics.push({ key: "revenue", current_value: revenue });
  if (margin !== null) metrics.push({ key: "gross_margin", current_value: margin });
  return {
    insight_id: id, rule_id: rule, title, category: rule.startsWith("product") ? "product" : "revenue",
    severity, supporting_metrics: metrics, observation_count: 10, recommended_action: action,
    triggering_rule: { observed_value: "0.6" },
  };
}

test("decimal-safe formatting rounds financial display values without changing source precision", () => {
  assert.equal(formatting.formatPercent("0.6439718576650716120779746984"), "64.40%");
  assert.equal(formatting.formatPercent("0.64395"), "64.40%");
  assert.equal(formatting.formatMetricChange("-5.126", "percentage_points"), "-5.13 pp");
  assert.equal(formatting.formatCurrency("1234567.895", "INR"), "₹12,34,567.90");
  assert.equal(formatting.formatCurrency("1234567.895", "USD"), "$1,234,567.90");
  assert.equal(formatting.formatCurrency("1234.5", "XYZ"), "XYZ 1,234.50");
  assert.equal(formatting.formatCount("12345.6"), "12,346");
  assert.equal(formatting.formatMetricValue(null, "currency", "INR"), "Unavailable");
  assert.equal(formatting.roundDecimalString("-0.004", 2), "0.00");
  assert.equal(formatting.roundDecimalString("9.995e2", 2), "999.50");
});

test("priority ranking uses severity, then exact gross profit, revenue, margin and stable names", () => {
  const values = [
    insight({ id: "z", title: "Zeta", profit: "100.00", revenue: "900", margin: "0.8" }),
    insight({ id: "a", title: "Alpha", profit: "100.0001", revenue: "1", margin: "0.1" }),
    insight({ id: "revenue-tie", title: "Beta", profit: "100.00", revenue: "901", margin: "0.2" }),
    insight({ id: "margin-tie", title: "Gamma", profit: "100.00", revenue: "900", margin: "0.9" }),
    insight({ id: "warning", severity: "warning", rule: "data_quality_warning_rate", title: "Quality" }),
    insight({ id: "high", severity: "high", rule: "product_low_margin", title: "Risk" }),
  ];
  assert.equal(presentation.rankInsights(values).map((item) => item.insight_id).join(","), "high,warning,a,revenue-tie,margin-tie,z");
});

test("default display caps opportunities at five while retaining every risk and warning", () => {
  const values = Array.from({ length: 8 }, (_, index) => insight({
    id: `opp-${index}`, title: `Product ${index}`, profit: String(100 - index), revenue: String(200 - index), margin: "0.6",
  }));
  values.push(insight({ id: "warning", severity: "warning", rule: "data_quality_warning_rate" }));
  values.push(insight({ id: "high", severity: "high", rule: "product_low_margin" }));
  assert.equal(presentation.selectVisibleInsights(values, false).length, 7);
  assert.equal(presentation.selectVisibleInsights(values, true).length, 10);
  assert.equal(presentation.selectVisibleInsights(values, false).filter((item) => item.severity === "opportunity").map((item) => item.insight_id).join(","), "opp-0,opp-1,opp-2,opp-3,opp-4");
});

test("grouping is deterministic and summary explains product margin limitations", () => {
  const first = insight({ id: "one", title: "High gross margin: A" });
  const second = insight({ id: "two", title: "High gross margin: B" });
  const groups = presentation.groupInsights([second, first]);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].insights.map((item) => item.insight_id).join(","), "one,two");
  const summary = presentation.executiveSummary({
    insight_counts: { total: 2, high: 0, warning: 0, opportunity: 2, info: 0 },
    insights: [first, second], suppression_reasons: [],
  });
  assert.match(summary, /ranked by gross profit contribution, then revenue and gross margin/);
  assert.match(summary, /does not establish demand or growth potential/);
  assert.doesNotMatch(summary, /confidence|projected financial/i);
});
