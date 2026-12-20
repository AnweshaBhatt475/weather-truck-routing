import { RISK_COLORS, RISK_LABELS, RISK_ORDER } from "../../utils/colors";
import "./Legend.css";

export function Legend() {
  return (
    <div className="map-legend">
      <div className="map-legend-title">Checkpoint risk</div>
      <ul className="map-legend-list">
        {RISK_ORDER.map((level) => (
          <li key={level} className="map-legend-item">
            <span
              className="map-legend-dot"
              style={{ backgroundColor: RISK_COLORS[level] }}
            />
            <span>{RISK_LABELS[level]}</span>
          </li>
        ))}
        <li className="map-legend-item">
          <span
            className="map-legend-dot"
            style={{ backgroundColor: "#9ca3af" }}
          />
          <span>No forecast</span>
        </li>
      </ul>
    </div>
  );
}
