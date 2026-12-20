import { useId } from "react";
import { formatDateTime } from "../../utils/format";
import "./TimeSlider.css";

interface TimeSliderProps {
  hour: number;
  onChange: (hour: number) => void;
  startHourUtc: string | null;
  visible: boolean;
  onToggleVisible: (v: boolean) => void;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  unavailableFromHour: number | null;
}

function formatOffsetDateTime(startHourUtc: string | null, hourOffset: number): string {
  if (!startHourUtc) {
    return "Forecast time unavailable";
  }
  const baseMs = Date.parse(startHourUtc);
  if (Number.isNaN(baseMs)) {
    return startHourUtc;
  }
  const targetIso = new Date(baseMs + hourOffset * 3_600_000).toISOString();
  return formatDateTime(targetIso);
}

export function TimeSlider({
  hour,
  onChange,
  startHourUtc,
  visible,
  onToggleVisible,
  loading,
  error,
  onRetry,
  unavailableFromHour,
}: TimeSliderProps) {
  const checkboxId = useId();
  const showUnavailableNotice =
    unavailableFromHour !== null && hour >= unavailableFromHour;

  return (
    <div className="time-slider-card">
      <div className="time-slider-header">
        <label className="time-slider-toggle" htmlFor={checkboxId}>
          <input
            id={checkboxId}
            type="checkbox"
            checked={visible}
            onChange={(e) => onToggleVisible(e.target.checked)}
          />
          <span>Weather heatmap</span>
        </label>
        {loading && <span className="time-slider-loading">Loading heatmap...</span>}
      </div>

      {error && (
        <div className="time-slider-error" role="alert">
          <span>{error}</span>
          <button type="button" className="time-slider-retry" onClick={onRetry}>
            Retry
          </button>
        </div>
      )}

      {visible && (
        <div className="time-slider-body">
          <div className="time-slider-readout">
            <span className="time-slider-offset">+{hour} h</span>
            <span className="time-slider-datetime">
              {formatOffsetDateTime(startHourUtc, hour)}
            </span>
          </div>

          <input
            type="range"
            className="time-slider-range"
            min={0}
            max={48}
            step={1}
            value={hour}
            aria-label="Forecast hour"
            onChange={(e) => onChange(Number(e.target.value))}
          />

          <div className="time-slider-ticks" aria-hidden="true">
            <span>Now/Depart</span>
            <span>+12h</span>
            <span>+24h</span>
            <span>+36h</span>
            <span>+48h</span>
          </div>

          {showUnavailableNotice && (
            <div className="time-slider-unavailable">
              No forecast for this hour in part of the corridor
            </div>
          )}

          <div className="time-slider-legend">
            <div className="time-slider-gradient" aria-hidden="true" />
            <div className="time-slider-legend-labels">
              <span>Low</span>
              <span>No Travel</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
