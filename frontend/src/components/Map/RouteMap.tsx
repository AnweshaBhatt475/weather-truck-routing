import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  CircleLayerSpecification,
  ExpressionSpecification,
  FilterSpecification,
  LineLayerSpecification,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import Map, {
  Layer,
  NavigationControl,
  Popup,
  Source,
  type MapLayerMouseEvent,
  type MapRef,
} from "react-map-gl/maplibre";
import type { HeatmapResponse, RouteDto } from "../../types/api";
import { RISK_COLORS } from "../../utils/colors";
import { boundsOf, decodeRoute, routeColor } from "../../utils/geo";
import { CheckpointPopup } from "../CheckpointPopup/CheckpointPopup";
import { HeatmapLayer } from "./HeatmapLayer";
import { Legend } from "./Legend";
import "./RouteMap.css";

import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";

maplibregl.setWorkerUrl(workerUrl);

interface RouteMapProps {
  routes: RouteDto[];
  selectedRouteId: string | null;
  recommendedRouteId: string | null;
  onSelectRoute: (id: string) => void;
  heatmap?: HeatmapResponse | null;
  heatmapHour?: number;
  showHeatmap?: boolean;
}

interface SelectedCheckpointRef {
  routesRef: RouteDto[];
  routeId: string;
  index: number;
}

interface DecodedRouteItem {
  route: RouteDto;
  coords: [number, number][];
  geojson: GeoJSON.Feature<GeoJSON.LineString>;
  casingPaint: LineLayerSpecification["paint"];
  linePaint: LineLayerSpecification["paint"];
}

const INITIAL_VIEW_STATE = {
  longitude: -98,
  latitude: 39,
  zoom: 3.5,
};

const LINE_LAYOUT: LineLayerSpecification["layout"] = {
  "line-cap": "round",
  "line-join": "round",
};

const CHECKPOINT_COLOR_EXPRESSION: ExpressionSpecification = [
  "match",
  ["get", "risk"],
  "low",
  RISK_COLORS.low,
  "moderate",
  RISK_COLORS.moderate,
  "high",
  RISK_COLORS.high,
  "severe",
  RISK_COLORS.severe,
  "no_travel",
  RISK_COLORS.no_travel,
  "#9ca3af",
];

const CHECKPOINT_PAINT: CircleLayerSpecification["paint"] = {
  "circle-color": CHECKPOINT_COLOR_EXPRESSION,
  "circle-radius": 6,
  "circle-stroke-color": "#ffffff",
  "circle-stroke-width": 2,
};

const ENDPOINT_FILTER: FilterSpecification = [
  "in",
  ["get", "label"],
  ["literal", ["A", "B"]],
];

const ENDPOINT_COLOR_EXPRESSION: ExpressionSpecification = [
  "match",
  ["get", "label"],
  "A",
  "#16a34a",
  "B",
  "#dc2626",
  "#16a34a",
];

const ENDPOINT_PAINT: CircleLayerSpecification["paint"] = {
  "circle-color": ENDPOINT_COLOR_EXPRESSION,
  "circle-radius": 10,
  "circle-stroke-color": "#ffffff",
  "circle-stroke-width": 3,
};

const POPUP_OFFSET = 10;

function RouteMapComponent({
  routes,
  selectedRouteId,
  recommendedRouteId,
  onSelectRoute,
  heatmap = null,
  heatmapHour = 0,
  showHeatmap = true,
}: RouteMapProps) {
  const mapRef = useRef<MapRef | null>(null);
  const [cursor, setCursor] = useState("auto");
  const [selectedCp, setSelectedCp] = useState<SelectedCheckpointRef | null>(null);

  const mapStyle = import.meta.env.VITE_MAP_STYLE ?? "";

  const decodedRoutes = useMemo(
    () =>
      routes.map((route) => {
        const coords = decodeRoute(route.geometry);
        return {
          route,
          coords,
          geojson: {
            type: "Feature" as const,
            properties: { id: route.id },
            geometry: {
              type: "LineString" as const,
              coordinates: coords,
            },
          },
        };
      }),
    [routes],
  );

  const orderedRoutes = useMemo<DecodedRouteItem[]>(() => {
    const withPaints = decodedRoutes.map((item) => {
      const isSelected = item.route.id === selectedRouteId;
      return {
        ...item,
        casingPaint: {
          "line-color": "#ffffff",
          "line-width": isSelected ? 10 : 6,
          "line-opacity": isSelected ? 1 : 0.7,
        },
        linePaint: {
          "line-color": routeColor(item.route.id),
          "line-width": isSelected ? 7 : 4,
          "line-opacity": isSelected ? 1 : 0.55,
        },
      };
    });
    const unselected = withPaints.filter(
      (item) => item.route.id !== selectedRouteId,
    );
    const selected = withPaints.filter(
      (item) => item.route.id === selectedRouteId,
    );
    return [...unselected, ...selected];
  }, [decodedRoutes, selectedRouteId]);

  const selectedRoute = useMemo<RouteDto | null>(
    () => routes.find((r) => r.id === selectedRouteId) ?? null,
    [routes, selectedRouteId],
  );

  const checkpointsGeoJson = useMemo<GeoJSON.FeatureCollection<GeoJSON.Point>>(() => {
    if (!selectedRoute) {
      return { type: "FeatureCollection", features: [] };
    }
    const lastIdx = selectedRoute.checkpoints.length - 1;
    return {
      type: "FeatureCollection",
      features: selectedRoute.checkpoints.map((cp, idx) => ({
        type: "Feature",
        properties: {
          index: cp.index,
          risk: cp.forecast_unavailable || cp.risk === null ? "" : cp.risk,
          label: idx === 0 ? "A" : idx === lastIdx ? "B" : "",
        },
        geometry: {
          type: "Point",
          coordinates: [cp.lng, cp.lat],
        },
      })),
    };
  }, [selectedRoute]);

  const interactiveLayerIds = useMemo<string[]>(() => {
    const lineIds = routes.map((r) => `route-line-${r.id}`);
    return [...lineIds, "checkpoint-circles"];
  }, [routes]);

  useEffect(() => {
    if (decodedRoutes.length === 0) {
      return;
    }
    const bounds = boundsOf(decodedRoutes.map((item) => item.coords));
    if (bounds && mapRef.current) {
      mapRef.current.fitBounds(bounds, { padding: 60, duration: 600 });
    }
  }, [decodedRoutes]);

  const activeCheckpoint = useMemo(() => {
    if (
      !selectedCp ||
      selectedCp.routesRef !== routes ||
      selectedCp.routeId !== selectedRouteId
    ) {
      return null;
    }
    const route = routes.find((r) => r.id === selectedCp.routeId);
    if (!route) {
      return null;
    }
    return route.checkpoints.find((cp) => cp.index === selectedCp.index) ?? null;
  }, [routes, selectedRouteId, selectedCp]);

  const handleClick = useCallback(
    (event: MapLayerMouseEvent): void => {
      const feature = event.features?.[0];
      const layerId = feature?.layer?.id;
      if (!feature || !layerId) {
        return;
      }

      if (layerId === "checkpoint-circles" && selectedRouteId) {
        const rawIndex = feature.properties?.index;
        const cpIndex = Number(rawIndex);
        if (Number.isInteger(cpIndex)) {
          setSelectedCp({ routesRef: routes, routeId: selectedRouteId, index: cpIndex });
        }
        return;
      }

      if (layerId.startsWith("route-line-")) {
        const clickedId = layerId.slice("route-line-".length);
        onSelectRoute(clickedId);
      }
    },
    [onSelectRoute, routes, selectedRouteId],
  );

  const handleMouseEnter = useCallback((): void => {
    setCursor("pointer");
  }, []);

  const handleMouseLeave = useCallback((): void => {
    setCursor("auto");
  }, []);

  const handleClosePopup = useCallback((): void => {
    setSelectedCp(null);
  }, []);

  return (
    <div
      className="route-map-container"
      data-recommended-route={recommendedRouteId ?? undefined}
    >
      <Map
        ref={mapRef}
        mapLib={maplibregl}
        initialViewState={INITIAL_VIEW_STATE}
        mapStyle={mapStyle}
        cursor={cursor}
        interactiveLayerIds={interactiveLayerIds}
        onClick={handleClick}
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
      >
        <NavigationControl position="top-right" />

        {orderedRoutes.map(({ route, geojson, casingPaint, linePaint }) => (
          <Source
            key={route.id}
            id={`route-source-${route.id}`}
            type="geojson"
            data={geojson}
          >
            <Layer
              id={`route-casing-${route.id}`}
              type="line"
              layout={LINE_LAYOUT}
              paint={casingPaint}
            />
            <Layer
              id={`route-line-${route.id}`}
              type="line"
              layout={LINE_LAYOUT}
              paint={linePaint}
            />
          </Source>
        ))}

        {showHeatmap && heatmap && orderedRoutes.length > 0 && (
          <HeatmapLayer
            data={heatmap}
            hour={heatmapHour}
            beforeId={`route-casing-${orderedRoutes[0].route.id}`}
          />
        )}

        {selectedRoute && (
          <Source id="checkpoints-source" type="geojson" data={checkpointsGeoJson}>
            <Layer
              id="endpoint-circles"
              type="circle"
              filter={ENDPOINT_FILTER}
              paint={ENDPOINT_PAINT}
            />
            <Layer
              id="checkpoint-circles"
              type="circle"
              paint={CHECKPOINT_PAINT}
            />
          </Source>
        )}

        {activeCheckpoint && (
          <Popup
            longitude={activeCheckpoint.lng}
            latitude={activeCheckpoint.lat}
            offset={POPUP_OFFSET}
            closeOnClick={true}
            maxWidth="280px"
            onClose={handleClosePopup}
          >
            <CheckpointPopup checkpoint={activeCheckpoint} />
          </Popup>
        )}
      </Map>

      <Legend />
    </div>
  );
}

export const RouteMap = memo(RouteMapComponent);
