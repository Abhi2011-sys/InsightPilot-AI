"use client";

import { useAnalyticsFilters } from "./AnalyticsFilterContext";
import type { DatasetOption, FilterOptions } from "../../lib/insights";

export default function AnalyticsFilterPanel({
  datasets, options, busy, onApply, onReset, description = "Applied to every metric and insight",
}: {
  datasets: DatasetOption[];
  options: FilterOptions | null;
  busy: boolean;
  onApply: () => void;
  onReset?: () => void;
  description?: string;
}) {
  const filters = useAnalyticsFilters();
  const chooseDataset = (value: string) => {
    filters.setDatasetId(value);
    filters.resetDimensionsAndDates();
  };

  return <section className="filter-panel panel" aria-label="Global analytics filters">
    <div className="filter-title"><div><span className="panel-icon" aria-hidden="true">⌘</span><div><strong>Global filters</strong><small>{description}</small></div></div>
      <button className="reset-button" type="button" onClick={onReset ?? filters.resetFilters}>Reset filters <span aria-hidden="true">↻</span></button>
    </div>
    <div className="filter-grid">
      <label>Dataset<select aria-label="Dataset" value={filters.datasetId} onChange={(event) => chooseDataset(event.target.value)}>
        <option value="">Select a dataset</option>{datasets.map((item) => <option key={item.id} value={item.id}>{item.filename}</option>)}
      </select></label>
      <label>From<input aria-label="Start date" type="date" value={filters.startDate} onChange={(event) => filters.setStartDate(event.target.value)} /></label>
      <label>To<input aria-label="End date" type="date" value={filters.endDate} onChange={(event) => filters.setEndDate(event.target.value)} /></label>
      <label>Category<select aria-label="Category" value={filters.category} onChange={(event) => filters.setCategory(event.target.value)}>
        <option value="">All categories</option>{options?.categories.map((value) => <option key={value} value={value}>{value}</option>)}
      </select></label>
      <label>Product<select aria-label="Product" value={filters.product} onChange={(event) => filters.setProduct(event.target.value)}>
        <option value="">All products</option>{options?.products.map((value) => <option key={value} value={value}>{value}</option>)}
      </select></label>
      <label>Region<select aria-label="Region" value={filters.region} onChange={(event) => filters.setRegion(event.target.value)}>
        <option value="">All regions</option>{options?.regions.map((value) => <option key={value} value={value}>{value}</option>)}
      </select></label>
    </div>
    <div className="filter-foot">
      <label className="checkbox-label"><input type="checkbox" checked={filters.includeDuplicates} onChange={(event) => filters.setIncludeDuplicates(event.target.checked)} />
        Include exact duplicate rows <span>Duplicates are excluded by default. Repeated order IDs are not duplicates.</span>
      </label>
      <button className="apply-button" type="button" onClick={onApply} disabled={busy || !filters.datasetId}>
        {busy ? "Refreshing…" : "Apply filters"}<span aria-hidden="true">→</span>
      </button>
    </div>
  </section>;
}
