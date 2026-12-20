export type RiskName = "low" | "moderate" | "high" | "severe" | "no_travel";

export interface GeocodeResult {
  label: string;
  lat: number;
  lng: number;
}

export type Place = string | { lat: number; lng: number };

export interface AnalyzeRequest {
  origin: Place;
  destination: Place;
  departure_time: string;
  load_lbs: number;
  interval_miles: 10 | 25 | 50;
}

export interface CheckpointDto {
  index: number;
  mile: number;
  lat: number;
  lng: number;
  eta: string;
  segment_miles: number;
  wind_mph: number | null;
  rain_in_hr: number | null;
  snow_in_hr: number | null;
  forecast_unavailable: boolean;
  risk: RiskName | null;
  risk_value: number | null;
  reasons: string[];
}

export interface RouteSummaryDto {
  route_id: string;
  distance_miles: number;
  duration_seconds: number;
  arrival: string;
  miles_by_level: Record<RiskName, number>;
  unknown_miles: number;
  avg_risk: number;
  blocked: boolean;
}

export interface RouteDto {
  id: string;
  geometry: string;
  distance_miles: number;
  duration_seconds: number;
  summary: RouteSummaryDto;
  checkpoints: CheckpointDto[];
  rank: number;
}

export interface AnalyzeResponse {
  routes: RouteDto[];
  recommended_route_id: string;
  explanation: string;
  warnings: string[];
}

export interface HeatmapRequest {
  geometries: string[];
  load_lbs: number;
  start_time?: string;
  spacing_miles?: 10 | 25;
  include_lateral?: boolean;
}

export interface GeoJsonPointGeometry {
  type: "Point";
  coordinates: [number, number];
}

export interface HeatmapFeature {
  type: "Feature";
  geometry: GeoJsonPointGeometry;
  properties: Record<string, number>;
}

export interface HeatmapMeta {
  start_hour_utc: string;
  hours: number;
  point_count: number;
  spacing_miles: number;
  unavailable_value: number;
  load_lbs: number;
}

export interface HeatmapResponse {
  type: "FeatureCollection";
  features: HeatmapFeature[];
  meta: HeatmapMeta;
}

export interface ApiErrorBody {
  error: string;
  details?: Record<string, string[]>;
  retryable?: boolean;
}
