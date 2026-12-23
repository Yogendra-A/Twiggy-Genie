import { Clock, Search, Star } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { ApiError, apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { DietType, RestaurantSummary } from "../types/api";

const CITIES = ["", "Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const CUISINES = [
  "",
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Seafood",
  "Desserts",
];

export function ExplorePage() {
  const { user } = useAuth();
  const [city, setCity] = useState(user?.city ?? "");
  const [query, setQuery] = useState("");
  const [cuisine, setCuisine] = useState("");
  const [diet, setDiet] = useState<DietType | "">(user?.diet ?? "");
  const [minRating, setMinRating] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [maxSpice, setMaxSpice] = useState("");
  const [maxEta, setMaxEta] = useState("");

  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadRestaurants = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.searchRestaurants({
        city: city || undefined,
        query: query.trim() || undefined,
        cuisine: cuisine || undefined,
        diet: diet || undefined,
        min_rating: minRating ? Number(minRating) : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        max_spice: maxSpice !== "" ? Number(maxSpice) : undefined,
        max_eta: maxEta ? Number(maxEta) : undefined,
        limit: 40,
      });
      setRestaurants(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load restaurants");
    } finally {
      setLoading(false);
    }
  }, [city, query, cuisine, diet, minRating, maxPrice, maxSpice, maxEta]);

  useEffect(() => {
    void loadRestaurants();
  }, [loadRestaurants]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void loadRestaurants();
  };

  return (
    <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink">Explore restaurants</h1>
          <p className="mt-1 text-sm text-muted">
            Filtered by your active profile guardrails ({user?.diet}
            {user && user.allergens.length > 0
              ? ` · avoiding ${user.allergens.join(", ")}`
              : ""}
            ). Delivery ETAs are simulated from prep time and straight-line distance.
          </p>
        </div>
        <span className="text-xs font-medium text-muted">
          {total} open restaurant{total === 1 ? "" : "s"}
        </span>
      </div>

      <form
        onSubmit={handleSubmit}
        className="mt-5 grid gap-3 rounded-2xl border border-line bg-surface p-4 shadow-sm sm:grid-cols-2 lg:grid-cols-4"
      >
        <div className="relative lg:col-span-2">
          <label htmlFor="exp-query" className="sr-only">
            Search restaurant or dish
          </label>
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-muted" />
          <input
            id="exp-query"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search restaurant, cuisine, or dish..."
            className="w-full rounded-lg border border-line bg-cream/50 py-2 pl-9 pr-3 text-sm"
          />
        </div>

        <select
          aria-label="Filter by city"
          value={city}
          onChange={(e) => setCity(e.target.value)}
          className="rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
        >
          {CITIES.map((c) => (
            <option key={c || "all"} value={c}>
              {c || "All cities"}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by cuisine"
          value={cuisine}
          onChange={(e) => setCuisine(e.target.value)}
          className="rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
        >
          {CUISINES.map((c) => (
            <option key={c || "all"} value={c}>
              {c || "All cuisines"}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by diet"
          value={diet}
          onChange={(e) => setDiet(e.target.value as DietType | "")}
          className="rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
        >
          <option value="veg">Veg</option>
          <option value="eggetarian">Eggetarian</option>
          <option value="jain">Jain</option>
          <option value="nonveg">Non-veg</option>
        </select>

        <input
          aria-label="Maximum dish price"
          type="number"
          min={1}
          value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)}
          placeholder="Max price (₹)"
          className="rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
        />

        <input
          aria-label="Maximum spice level"
          type="number"
          min={0}
          max={5}
          value={maxSpice}
          onChange={(e) => setMaxSpice(e.target.value)}
          placeholder="Max spice (0-5)"
          className="rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
        />

        <div className="flex gap-2">
          <input
            aria-label="Maximum ETA minutes"
            type="number"
            min={1}
            value={maxEta}
            onChange={(e) => setMaxEta(e.target.value)}
            placeholder="Max ETA (m)"
            className="w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
          />
          <input
            aria-label="Minimum rating"
            type="number"
            min={0}
            max={5}
            step={0.1}
            value={minRating}
            onChange={(e) => setMinRating(e.target.value)}
            placeholder="Min ★"
            className="w-24 rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
          />
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          {error}
        </div>
      )}

      {loading ? (
        <div className="mt-8 text-center text-sm text-muted">
          Loading restaurants...
        </div>
      ) : restaurants.length === 0 ? (
        <div className="mt-8 rounded-2xl border border-line bg-surface p-8 text-center">
          <p className="text-sm font-medium text-ink">
            No matching restaurants found.
          </p>
          <p className="mt-1 text-xs text-muted">
            Try widening your price, spice, or ETA filters.
          </p>
        </div>
      ) : (
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {restaurants.map((r) => (
            <Link
              key={r.id}
              to={`/restaurants/${r.id}`}
              className="group flex flex-col justify-between rounded-2xl border border-line bg-surface p-5 shadow-sm transition-colors hover:border-coral/40"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="text-[11px] font-medium text-muted">
                      {r.id} · {r.city}
                    </span>
                    <h2 className="text-base font-semibold text-ink group-hover:text-coral">
                      {r.name}
                    </h2>
                  </div>
                  <span className="inline-flex items-center gap-1 rounded-md bg-leaf-soft px-2 py-0.5 text-xs font-semibold text-leaf">
                    <Star className="h-3 w-3 fill-current" />
                    {r.rating.toFixed(1)}
                  </span>
                </div>

                <p className="mt-1 text-xs font-medium text-muted">
                  {r.cuisine} · {"₹".repeat(r.price_band)}
                </p>
                <p className="mt-2 line-clamp-2 text-xs text-muted">
                  {r.untrusted_description}
                </p>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-xs text-muted">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" />
                  ~{r.estimated_eta.eta_minutes} mins (est.)
                </span>
                <span className="font-semibold text-coral">View menu →</span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
