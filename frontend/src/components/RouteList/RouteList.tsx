import type { RouteDto } from "../../types/api";
import { RISK_COLORS, RISK_LABELS, RISK_ORDER } from "../../utils/colors";
import { formatDateTime, formatDuration, formatMiles } from "../../utils/format";
import { routeColor, routeLabel } from "../../utils/geo";
import "./RouteList.css";

interface RouteListProps {
  routes: RouteDto[];
  selectedRouteId: string | null;
  recommendedRouteId: string | null;
  onSelect: (id: string) => void;
}

export function RouteList({
  routes,
  selectedRouteId,
  recommendedRouteId,
  onSelect,
}: RouteListProps) {
  if (routes.length === 0) {
    return null;
  }

  const minDurationSeconds = Math.min(
    ...routes.map((route) => route.summary.duration_seconds),
  );

  return (
    <div className="route-list">
      {routes.map((route) => {
        const { summary } = route;
        const isSelected = route.id === selectedRouteId;
        const isRecommended = route.id === recommendedRouteId;
        const color = routeColor(route.id);
        const label = routeLabel(route.id);
        const diffMinutes = Math.round(
          (summary.duration_seconds - minDurationSeconds) / 60,
        );

        const knownMiles = RISK_ORDER.reduce(
          (acc, level) => acc + (summary.miles_by_level[level] ?? 0),
          0,
        );
        const totalBarMiles = knownMiles + summary.unknown_miles;

        const breakdownParts = RISK_ORDER.filter(
          (level) => (summary.miles_by_level[level] ?? 0) > 0,
        ).map(
          (level) =>
            `${RISK_LABELS[level]} ${Math.round(summary.miles_by_level[level])} mi`,
        );

        return (
          <button
            key={route.id}
            type="button"
            className={`route-card${isSelected ? " is-selected" : ""}`}
            style={isSelected ? { borderLeftColor: color } : undefined}
            aria-pressed={isSelected}
            aria-label={`${label}, ${formatDuration(summary.duration_seconds)}, ${formatMiles(summary.distance_miles)}${isRecommended ? ", Recommended" : ""}${summary.blocked ? ", Blocked" : ""}`}
            onClick={() => onSelect(route.id)}
          >
            <div className="route-card-top">
              <div className="route-card-title-row">
                <span
                  className="route-card-swatch"
                  style={{ backgroundColor: color }}
                />
                <span className="route-card-name">{label}</span>
              </div>
              <div className="route-card-badges">
                {isRecommended && (
                  <span className="route-badge route-badge-recommended">
                    Recommended
                  </span>
                )}
                {summary.blocked && (
                  <span className="route-badge route-badge-blocked">
                    Blocked
                  </span>
                )}
              </div>
            </div>

            <div className="route-card-timing">
              <span className="route-card-duration">
                {formatDuration(summary.duration_seconds)}
              </span>
              {diffMinutes > 0 && (
                <span className="route-card-delta">
                  +{diffMinutes} min vs fastest
                </span>
              )}
            </div>

            <div className="route-card-meta">
              <span>Arrives {formatDateTime(summary.arrival)}</span>
              <span>
                {formatMiles(summary.distance_miles)} · Avg risk{" "}
                {summary.avg_risk.toFixed(2)} / 4
              </span>
            </div>

            {totalBarMiles > 0 && (
              <div className="route-risk-bar" aria-hidden="true">
                {RISK_ORDER.map((level) => {
                  const miles = summary.miles_by_level[level] ?? 0;
                  if (miles <= 0) {
                    return null;
                  }
                  const pct = (miles / totalBarMiles) * 100;
                  return (
                    <div
                      key={level}
                      className="route-risk-segment"
                      style={{
                        flexBasis: `${pct}%`,
                        backgroundColor: RISK_COLORS[level],
                      }}
                      title={`${RISK_LABELS[level]}: ${Math.round(miles)} mi`}
                    />
                  );
                })}
                {summary.unknown_miles > 0 && (
                  <div
                    className="route-risk-segment"
                    style={{
                      flexBasis: `${(summary.unknown_miles / totalBarMiles) * 100}%`,
                      backgroundColor: "#9ca3af",
                    }}
                    title={`No forecast: ${Math.round(summary.unknown_miles)} mi`}
                  />
                )}
              </div>
            )}

            {breakdownParts.length > 0 && (
              <div className="route-risk-summary">
                {breakdownParts.join(" · ")}
              </div>
            )}

            {summary.unknown_miles > 0 && (
              <div className="route-unknown-note">
                No forecast for {Math.round(summary.unknown_miles)} mi
              </div>
            )}
          </button>
        );
      })}
    </div>
  );
}
