import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { useGeocode } from "../../hooks/useGeocode";
import type { AnalyzeRequest, GeocodeResult, Place } from "../../types/api";
import { defaultDepartureLocal, toUtcIso } from "../../utils/format";
import "./TripForm.css";

interface TripFormProps {
  loading: boolean;
  onSubmit: (req: AnalyzeRequest) => void;
}

interface PlaceAutocompleteProps {
  id: string;
  label: string;
  value: string;
  placeholder: string;
  error?: string;
  onTextChange: (nextText: string) => void;
  onSelectResult: (result: GeocodeResult) => void;
}

function PlaceAutocomplete({
  id,
  label,
  value,
  placeholder,
  error,
  onTextChange,
  onSelectResult,
}: PlaceAutocompleteProps) {
  const listboxId = useId();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const { results, loading } = useGeocode(searchQuery);

  useEffect(() => {
    const handlePointerDown = (event: MouseEvent): void => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
        setActiveIndex(-1);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, []);

  const showDropdown = isOpen && (results.length > 0 || loading);

  const pickResult = (item: GeocodeResult): void => {
    onSelectResult(item);
    setSearchQuery("");
    setIsOpen(false);
    setActiveIndex(-1);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    if (!showDropdown) {
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((prev) => (results.length === 0 ? -1 : (prev + 1) % results.length));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((prev) =>
        results.length === 0 ? -1 : (prev - 1 + results.length) % results.length,
      );
    } else if (event.key === "Enter" && activeIndex >= 0 && activeIndex < results.length) {
      event.preventDefault();
      const chosen = results[activeIndex];
      if (chosen) {
        pickResult(chosen);
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      setIsOpen(false);
      setActiveIndex(-1);
    }
  };

  return (
    <div className="trip-field" ref={containerRef}>
      <label className="trip-label" htmlFor={id}>
        {label}
      </label>
      <div className="autocomplete-wrap">
        <input
          id={id}
          type="text"
          className={`trip-input${error ? " trip-input-invalid" : ""}`}
          value={value}
          placeholder={placeholder}
          autoComplete="off"
          aria-autocomplete="list"
          aria-expanded={showDropdown}
          aria-controls={listboxId}
          aria-activedescendant={
            showDropdown && activeIndex >= 0
              ? `${listboxId}-option-${activeIndex}`
              : undefined
          }
          onChange={(e) => {
            const next = e.target.value;
            onTextChange(next);
            setSearchQuery(next);
            setIsOpen(next.trim().length >= 3);
            setActiveIndex(-1);
          }}
          onFocus={() => {
            if (searchQuery.trim().length >= 3 && results.length > 0) {
              setIsOpen(true);
            }
          }}
          onKeyDown={handleKeyDown}
        />
        {showDropdown && (
          <ul id={listboxId} role="listbox" className="autocomplete-list">
            {loading && results.length === 0 ? (
              <li className="autocomplete-status">Searching...</li>
            ) : (
              results.map((item, idx) => (
                <li
                  key={`${item.label}-${item.lat}-${item.lng}`}
                  id={`${listboxId}-option-${idx}`}
                  role="option"
                  aria-selected={idx === activeIndex}
                  className={`autocomplete-option${idx === activeIndex ? " is-active" : ""}`}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    pickResult(item);
                  }}
                >
                  {item.label}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
      {error && <span className="trip-error">{error}</span>}
    </div>
  );
}

interface FormErrors {
  origin?: string;
  destination?: string;
  departure?: string;
  load?: string;
}

export function TripForm({ loading, onSubmit }: TripFormProps) {
  const [originText, setOriginText] = useState("Chicago, IL");
  const [originCoords, setOriginCoords] = useState<{ lat: number; lng: number } | null>(null);
  const [destText, setDestText] = useState("Denver, CO");
  const [destCoords, setDestCoords] = useState<{ lat: number; lng: number } | null>(null);
  const [departureLocal, setDepartureLocal] = useState<string>(() => defaultDepartureLocal());
  const [loadLbs, setLoadLbs] = useState("35000");
  const [intervalMiles, setIntervalMiles] = useState<10 | 25 | 50>(25);
  const [errors, setErrors] = useState<FormErrors>({});

  const originId = useId();
  const destId = useId();
  const departureId = useId();
  const loadId = useId();
  const intervalId = useId();

  const handleSubmit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();

    const nextErrors: FormErrors = {};
    if (!originText.trim()) {
      nextErrors.origin = "Origin is required.";
    }
    if (!destText.trim()) {
      nextErrors.destination = "Destination is required.";
    }
    if (!departureLocal || Number.isNaN(new Date(departureLocal).getTime())) {
      nextErrors.departure = "Valid departure time is required.";
    }
    const parsedLoad = Number(loadLbs);
    if (!Number.isFinite(parsedLoad) || parsedLoad <= 0 || parsedLoad > 150_000) {
      nextErrors.load = "Load weight must be between 1 and 150,000 lb.";
    }

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }

    const origin: Place = originCoords ?? originText.trim();
    const destination: Place = destCoords ?? destText.trim();

    onSubmit({
      origin,
      destination,
      departure_time: toUtcIso(departureLocal),
      load_lbs: parsedLoad,
      interval_miles: intervalMiles,
    });
  };

  return (
    <form className="trip-form" onSubmit={handleSubmit} noValidate>
      <PlaceAutocomplete
        id={originId}
        label="Origin"
        value={originText}
        placeholder="City, state, or address"
        error={errors.origin}
        onTextChange={(next) => {
          setOriginText(next);
          setOriginCoords(null);
        }}
        onSelectResult={(item) => {
          setOriginText(item.label);
          setOriginCoords({ lat: item.lat, lng: item.lng });
          setErrors((prev) => ({ ...prev, origin: undefined }));
        }}
      />

      <PlaceAutocomplete
        id={destId}
        label="Destination"
        value={destText}
        placeholder="City, state, or address"
        error={errors.destination}
        onTextChange={(next) => {
          setDestText(next);
          setDestCoords(null);
        }}
        onSelectResult={(item) => {
          setDestText(item.label);
          setDestCoords({ lat: item.lat, lng: item.lng });
          setErrors((prev) => ({ ...prev, destination: undefined }));
        }}
      />

      <div className="trip-field">
        <label className="trip-label" htmlFor={departureId}>
          Departure (local time)
        </label>
        <input
          id={departureId}
          type="datetime-local"
          className={`trip-input${errors.departure ? " trip-input-invalid" : ""}`}
          value={departureLocal}
          onChange={(e) => setDepartureLocal(e.target.value)}
        />
        {errors.departure && <span className="trip-error">{errors.departure}</span>}
      </div>

      <div className="trip-row">
        <div className="trip-field">
          <label className="trip-label" htmlFor={loadId}>
            Load Weight (lb)
          </label>
          <input
            id={loadId}
            type="number"
            min={1}
            max={150000}
            step={500}
            className={`trip-input${errors.load ? " trip-input-invalid" : ""}`}
            value={loadLbs}
            onChange={(e) => setLoadLbs(e.target.value)}
          />
          <span className="trip-help">
            Over 30,000 lb: no travel at 45 mph winds. Over 40,000 lb: severe at 35 mph winds.
          </span>
          {errors.load && <span className="trip-error">{errors.load}</span>}
        </div>

        <div className="trip-field trip-field-compact">
          <label className="trip-label" htmlFor={intervalId}>
            Checkpoint Interval
          </label>
          <select
            id={intervalId}
            className="trip-input"
            value={intervalMiles}
            onChange={(e) => setIntervalMiles(Number(e.target.value) as 10 | 25 | 50)}
          >
            <option value={10}>10 mi</option>
            <option value={25}>25 mi</option>
            <option value={50}>50 mi</option>
          </select>
        </div>
      </div>

      <button type="submit" className="trip-submit" disabled={loading}>
        {loading ? "Analyzing routes..." : "Analyze Routes"}
      </button>
    </form>
  );
}
