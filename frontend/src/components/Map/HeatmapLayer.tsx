import { memo, useMemo } from "react";
import type { HeatmapLayerSpecification } from "maplibre-gl";
import { Layer, Source } from "react-map-gl/maplibre";
import type { HeatmapResponse } from "../../types/api";

interface HeatmapLayerProps {
  data: HeatmapResponse;
  hour: number;
  beforeId?: string;
}

const HEATMAP_RADIUS: NonNullable<HeatmapLayerSpecification["paint"]>["heatmap-radius"] = [
  "interpolate",
  ["linear"],
  ["zoom"],
  3,
  25,
  6,
  60,
  9,
  120,
  12,
  220,
];

const HEATMAP_COLOR: NonNullable<HeatmapLayerSpecification["paint"]>["heatmap-color"] = [
  "interpolate",
  ["linear"],
  ["heatmap-density"],
  0,
  "rgba(46,158,79,0)",
  0.1,
  "rgba(46,158,79,0.55)",
  0.3,
  "rgba(230,198,25,0.7)",
  0.5,
  "rgba(240,138,28,0.8)",
  0.7,
  "rgba(217,52,43,0.85)",
  1,
  "rgba(107,27,143,0.9)",
];

function HeatmapLayerComponent({ data, hour, beforeId }: HeatmapLayerProps) {
  const paint = useMemo<HeatmapLayerSpecification["paint"]>(() => {
    const key = `h${hour}`;
    return {
      "heatmap-weight": [
        "interpolate",
        ["linear"],
        ["coalesce", ["get", key], -1],
        -1,
        0,
        0,
        0.12,
        1,
        0.3,
        2,
        0.55,
        3,
        0.8,
        4,
        1,
      ],
      "heatmap-radius": HEATMAP_RADIUS,
      "heatmap-intensity": 1,
      "heatmap-opacity": 0.75,
      "heatmap-color": HEATMAP_COLOR,
    };
  }, [hour]);

  return (
    <Source id="heatmap-source" type="geojson" data={data}>
      <Layer
        id="heatmap-layer"
        type="heatmap"
        beforeId={beforeId}
        paint={paint}
      />
    </Source>
  );
}

export const HeatmapLayer = memo(HeatmapLayerComponent);
