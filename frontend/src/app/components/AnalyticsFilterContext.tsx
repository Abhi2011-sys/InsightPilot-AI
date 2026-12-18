"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";

export type AnalyticsFilters = {
  datasetId: string;
  startDate: string;
  endDate: string;
  category: string;
  product: string;
  region: string;
  includeDuplicates: boolean;
};

type FilterContextValue = AnalyticsFilters & {
  setDatasetId: (value: string) => void;
  setStartDate: (value: string) => void;
  setEndDate: (value: string) => void;
  setCategory: (value: string) => void;
  setProduct: (value: string) => void;
  setRegion: (value: string) => void;
  setIncludeDuplicates: (value: boolean) => void;
  resetFilters: () => void;
  resetDimensionsAndDates: () => void;
};

const AnalyticsFilterContext = createContext<FilterContextValue | null>(null);

const defaults: AnalyticsFilters = {
  datasetId: "", startDate: "", endDate: "", category: "", product: "", region: "", includeDuplicates: false,
};

export function AnalyticsFilterProvider({ children }: { children: React.ReactNode }) {
  const [filters, setFilters] = useState<AnalyticsFilters>(defaults);
  const setDatasetId = useCallback((datasetId: string) => setFilters((current) => ({ ...current, datasetId })), []);
  const setStartDate = useCallback((startDate: string) => setFilters((current) => ({ ...current, startDate })), []);
  const setEndDate = useCallback((endDate: string) => setFilters((current) => ({ ...current, endDate })), []);
  const setCategory = useCallback((category: string) => setFilters((current) => ({ ...current, category, product: "" })), []);
  const setProduct = useCallback((product: string) => setFilters((current) => ({ ...current, product })), []);
  const setRegion = useCallback((region: string) => setFilters((current) => ({ ...current, region })), []);
  const setIncludeDuplicates = useCallback((includeDuplicates: boolean) => setFilters((current) => ({ ...current, includeDuplicates })), []);
  const resetFilters = useCallback(() => setFilters((current) => ({ ...defaults, datasetId: current.datasetId })), []);
  const resetDimensionsAndDates = useCallback(() => setFilters((current) => ({ ...current, startDate: "", endDate: "", category: "", product: "", region: "", includeDuplicates: false })), []);
  const value = useMemo<FilterContextValue>(() => ({
    ...filters,
    setDatasetId, setStartDate, setEndDate, setCategory, setProduct, setRegion,
    setIncludeDuplicates, resetFilters, resetDimensionsAndDates,
  }), [filters, setDatasetId, setStartDate, setEndDate, setCategory, setProduct, setRegion, setIncludeDuplicates, resetFilters, resetDimensionsAndDates]);

  return <AnalyticsFilterContext.Provider value={value}>{children}</AnalyticsFilterContext.Provider>;
}

export function useAnalyticsFilters() {
  const value = useContext(AnalyticsFilterContext);
  if (!value) throw new Error("useAnalyticsFilters must be used inside AnalyticsFilterProvider.");
  return value;
}
