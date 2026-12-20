import type { RiskName } from "../types/api";

export const RISK_COLORS: Record<RiskName, string> = {
  low: "#2e9e4f",
  moderate: "#e6c619",
  high: "#f08a1c",
  severe: "#d9342b",
  no_travel: "#6b1b8f",
};

export const RISK_LABELS: Record<RiskName, string> = {
  low: "Low",
  moderate: "Moderate",
  high: "High",
  severe: "Severe",
  no_travel: "No Travel",
};

export const RISK_ORDER: readonly RiskName[] = [
  "low",
  "moderate",
  "high",
  "severe",
  "no_travel",
];

export const ROUTE_COLORS: readonly string[] = [
  "#1f6feb",
  "#8957e5",
  "#0d9488",
];

export function riskFromValue(n: number): RiskName | null {
  if (n < 0 || !Number.isInteger(n) || n >= RISK_ORDER.length) {
    return null;
  }
  return RISK_ORDER[n] ?? null;
}
