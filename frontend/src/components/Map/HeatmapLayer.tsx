import { memo, useMemo } from "react";
import type { CircleLayerSpecification, ExpressionSpecification } from "maplibre-gl";
import { Layer, Source } from "react-map-gl/maplibre";
import type { HeatmapResponse } from "../../types/api";

interface HeatmapLayerProps {
  data: HeatmapResponse;
  hour: number;
  beforeId?: string;
}

const CIRCLE_RADIUS: NonNullable<CircleLayerSpecification["paint"]>["circle-radius"] = [
  "interpolate",
  ["linear"],
  ["zoom"],
  3,
  12,
  6,
  28,
  9,
  90,
  12,
  220,
];

function HeatmapLayerComponent({ data, hour, beforeId }: HeatmapLayerProps) {
  const paint = useMemo<CircleLayerSpecification["paint"]>(() => {
    const key = `h${hour}`;
    const val: ExpressionSpecification = ["to-number", ["coalesce", ["get", key], -1]];
    return {
      "circle-color": [
        "match",
        val,
        0,
        "#2e9e4f",
        1,
        "#e6c619",
        2,
        "#f08a1c",
        3,
        "#d9342b",
        4,
        "#6b1b8f",
        "rgba(0,0,0,0)",
      ],
      "circle-radius": CIRCLE_RADIUS,
      "circle-blur": 0.9,
      "circle-opacity": 0.5,
      "circle-pitch-alignment": "map",
    };
  }, [hour]);

  return (
    <Source id="heatmap-source" type="geojson" data={data}>
      <Layer
        id="heatmap-layer"
        type="circle"
        beforeId={beforeId}
        paint={paint}
      />
    </Source>
  );
}

export const HeatmapLayer = memo(HeatmapLayerComponent);
