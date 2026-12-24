import { CloudSun, Clock, Plus, Sparkles } from "lucide-react";

import type {
  ContextualRecommendationItem,
  ContextualRecommendationsResponse,
} from "../types/api";

interface Props {
  data: ContextualRecommendationsResponse | null;
  loading: boolean;
  onSelectDish: (item: ContextualRecommendationItem) => void;
  onAskGenie: (item: ContextualRecommendationItem) => void;
}

export function ContextualRecommendations({
  data,
  loading,
  onSelectDish,
  onAskGenie,
}: Props) {
  if (loading) {
    return (
      <div className="rounded-xl border border-line bg-surface p-3.5 text-xs text-muted">
        Loading contextual picks…
      </div>
    );
  }
  if (!data || data.recommendations.length === 0) {
    return null;
  }

  const weather = data.weather;
  const hasVerifiedWeather =
    (weather.source === "live" || weather.source === "cached") &&
    weather.temperature_c !== null &&
    weather.label !== null;

  return (
    <section
      aria-label="Contextual recommendations"
      className="rounded-xl border border-line bg-surface p-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
          <Sparkles className="h-3.5 w-3.5 text-coral" />
          <span>Picked for {data.time_context.label}</span>
        </div>
        <div className="flex items-center gap-2 text-[11px] text-muted">
          <span className="inline-flex items-center gap-1">
            <Clock className="h-3 w-3" />
            {data.city}
          </span>
          {hasVerifiedWeather && (
            <span className="inline-flex items-center gap-1 rounded-full bg-cream px-2 py-0.5 font-medium text-ink">
              <CloudSun className="h-3 w-3 text-coral" />
              {weather.label} · {weather.temperature_c}°C
            </span>
          )}
        </div>
      </div>

      <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
        {data.recommendations.map((item) => (
          <div
            key={item.dish_id}
            className="flex flex-col justify-between rounded-lg border border-line bg-cream/60 p-2.5 text-xs"
          >
            <div>
              <div className="flex items-start justify-between gap-2">
                <p className="font-semibold text-ink">{item.dish_name}</p>
                <span className="shrink-0 font-semibold text-ink">
                  ₹{item.price}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] text-muted">
                {item.restaurant_name} · ~{item.eta_minutes} mins
              </p>
              <ul className="mt-1.5 space-y-0.5 text-[11px] text-leaf">
                {item.reasons.map((reason, idx) => (
                  <li key={idx}>• {reason}</li>
                ))}
              </ul>
            </div>
            <div className="mt-2 flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => onSelectDish(item)}
                className="inline-flex items-center gap-1 rounded-md bg-coral px-2.5 py-1 text-[11px] font-medium text-white hover:bg-coral-hover"
              >
                <Plus className="h-3 w-3" />
                Add
              </button>
              <button
                type="button"
                onClick={() => onAskGenie(item)}
                className="rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink hover:bg-cream"
              >
                Ask Genie
              </button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
