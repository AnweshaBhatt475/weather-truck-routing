import type { CheckpointDto } from "../../types/api";
import { RISK_COLORS, RISK_LABELS } from "../../utils/colors";
import { formatDateTime } from "../../utils/format";
import "./CheckpointPopup.css";

interface CheckpointPopupProps {
  checkpoint: CheckpointDto;
}

export function CheckpointPopup({ checkpoint }: CheckpointPopupProps) {
  const risk = checkpoint.forecast_unavailable ? null : checkpoint.risk;
  const badgeColor = risk ? RISK_COLORS[risk] : "#9ca3af";
  const badgeLabel = risk ? RISK_LABELS[risk] : "Forecast unavailable";
  const mileDisplay = Number(checkpoint.mile.toFixed(1));

  return (
    <div className="cp-popup">
      <div className="cp-popup-header">
        <h3 className="cp-popup-title">
          Checkpoint {checkpoint.index + 1} · mile {mileDisplay}
        </h3>
        <div className="cp-popup-eta">{formatDateTime(checkpoint.eta)}</div>
      </div>

      <span
        className="cp-popup-badge"
        style={{ backgroundColor: badgeColor }}
      >
        {badgeLabel}
      </span>

      <div className="cp-popup-metrics">
        <div className="cp-popup-metric">
          <span className="cp-popup-metric-label">Wind</span>
          <span className="cp-popup-metric-value">
            {checkpoint.wind_mph !== null ? `${checkpoint.wind_mph.toFixed(1)} mph` : "–"}
          </span>
        </div>
        <div className="cp-popup-metric">
          <span className="cp-popup-metric-label">Rain</span>
          <span className="cp-popup-metric-value">
            {checkpoint.rain_in_hr !== null ? `${checkpoint.rain_in_hr.toFixed(2)} in/hr` : "–"}
          </span>
        </div>
        <div className="cp-popup-metric">
          <span className="cp-popup-metric-label">Snow</span>
          <span className="cp-popup-metric-value">
            {checkpoint.snow_in_hr !== null ? `${checkpoint.snow_in_hr.toFixed(2)} in/hr` : "–"}
          </span>
        </div>
      </div>

      {checkpoint.reasons.length > 0 && (
        <ul className="cp-popup-reasons">
          {checkpoint.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
