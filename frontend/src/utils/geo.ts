import { decode } from "@mapbox/polyline";
import { ROUTE_COLORS } from "./colors";

const ROUTE_INDEX: Record<string, number> = {
  A: 0,
  B: 1,
  C: 2,
};

export function decodeRoute(geometry: string): [number, number][] {
  return decode(geometry, 5).map(([lat, lng]) => [lng, lat]);
}

export function routeLabel(id: string): string {
  return `Route ${id}`;
}

export function routeColor(id: string): string {
  const index = ROUTE_INDEX[id] ?? 0;
  return ROUTE_COLORS[index] ?? ROUTE_COLORS[0] ?? "#1f6feb";
}

export function boundsOf(
  lines: [number, number][][],
): [[number, number], [number, number]] | null {
  let minLng = Infinity;
  let minLat = Infinity;
  let maxLng = -Infinity;
  let maxLat = -Infinity;
  let hasPoint = false;

  for (const line of lines) {
    for (const [lng, lat] of line) {
      hasPoint = true;
      if (lng < minLng) minLng = lng;
      if (lat < minLat) minLat = lat;
      if (lng > maxLng) maxLng = lng;
      if (lat > maxLat) maxLat = lat;
    }
  }

  if (!hasPoint) {
    return null;
  }

  return [
    [minLng, minLat],
    [maxLng, maxLat],
  ];
}
