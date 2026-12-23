import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError, apiClient } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { DietType } from "../types/api";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS: { value: DietType; label: string }[] = [
  { value: "veg", label: "Vegetarian" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "jain", label: "Jain" },
  { value: "nonveg", label: "Non-Vegetarian" },
];
const COMMON_ALLERGENS = [
  "peanut",
  "dairy",
  "gluten",
  "soy",
  "tree_nut",
  "egg",
  "shellfish",
];

export function RegisterPage() {
  const { setSession } = useAuth();
  const navigate = useNavigate();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [defaultBudget, setDefaultBudget] = useState("500");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const toggleAllergen = (item: string) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const budgetNum = defaultBudget.trim() ? Number(defaultBudget) : null;
      const res = await apiClient.register({
        name,
        email,
        password,
        city,
        diet,
        allergens,
        default_budget: budgetNum,
        delivery_address: deliveryAddress.trim() || null,
      });
      setSession(res.access_token, res.user);
      navigate("/app", { replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Unable to register right now"
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="mx-auto max-w-lg px-4 py-10 sm:px-6">
      <div className="rounded-2xl border border-line bg-surface p-6 shadow-sm">
        <h1 className="text-xl font-bold text-ink">Create your Twiggy Genie account</h1>
        <p className="mt-1 text-sm text-muted">
          Set your dietary preferences and allergies once—we enforce them everywhere.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-name" className="block text-xs font-semibold text-ink">
                Full name
              </label>
              <input
                id="reg-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="reg-city" className="block text-xs font-semibold text-ink">
                City
              </label>
              <select
                id="reg-city"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              >
                {CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-email" className="block text-xs font-semibold text-ink">
                Email
              </label>
              <input
                id="reg-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="reg-password" className="block text-xs font-semibold text-ink">
                Password (min 8 chars)
              </label>
              <input
                id="reg-password"
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label htmlFor="reg-address" className="block text-xs font-semibold text-ink">
              Delivery address
            </label>
            <input
              id="reg-address"
              type="text"
              value={deliveryAddress}
              onChange={(e) => setDeliveryAddress(e.target.value)}
              placeholder="e.g. 100ft Road, Indiranagar"
              className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="reg-diet" className="block text-xs font-semibold text-ink">
                Dietary preference
              </label>
              <select
                id="reg-diet"
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietType)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              >
                {DIETS.map((d) => (
                  <option key={d.value} value={d.value}>
                    {d.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="reg-budget" className="block text-xs font-semibold text-ink">
                Default budget (₹)
              </label>
              <input
                id="reg-budget"
                type="number"
                min={1}
                value={defaultBudget}
                onChange={(e) => setDefaultBudget(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <fieldset>
            <legend className="text-xs font-semibold text-ink">Allergens to avoid</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {COMMON_ALLERGENS.map((item) => {
                const active = allergens.includes(item);
                return (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleAllergen(item)}
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                      active
                        ? "border-coral bg-coral-soft text-coral"
                        : "border-line bg-cream text-muted hover:text-ink"
                    }`}
                  >
                    {item.replace("_", " ")}
                  </button>
                );
              })}
            </div>
          </fieldset>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-coral px-4 py-2.5 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
          >
            {submitting ? "Creating account..." : "Create account"}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-muted">
          Already have an account?{" "}
          <Link to="/login" className="font-semibold text-coral hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </main>
  );
}
