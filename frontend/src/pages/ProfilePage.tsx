import { useEffect, useState, type FormEvent } from "react";

import { ApiError, apiClient } from "../api/client";
import { useAuth } from "../context/useAuth";
import type { DietType, LanguageType } from "../types/api";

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

export function ProfilePage() {
  const { user, refreshProfile } = useAuth();
  const [name, setName] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [diet, setDiet] = useState<DietType>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [defaultBudget, setDefaultBudget] = useState("");
  const [preferredLanguage, setPreferredLanguage] =
    useState<LanguageType>("en");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    setName(user.name);
    setCity(user.city);
    setDeliveryAddress(user.delivery_address ?? "");
    setDiet(user.diet);
    setAllergens(user.allergens);
    setDefaultBudget(user.default_budget ? String(user.default_budget) : "");
    setPreferredLanguage(user.preferred_language ?? "en");
  }, [user]);

  const toggleAllergen = (item: string) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      await apiClient.updateProfile({
        name,
        city,
        delivery_address: deliveryAddress.trim() || null,
        diet,
        allergens,
        default_budget: defaultBudget.trim() ? Number(defaultBudget) : null,
        preferred_language: preferredLanguage,
      });
      await refreshProfile();
      setSavedMsg("Profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save profile");
    } finally {
      setSaving(false);
    }
  };

  return (
    <main className="mx-auto max-w-2xl px-4 py-8 sm:px-6">
      <div className="rounded-2xl border border-line bg-surface p-6 shadow-sm">
        <h1 className="text-xl font-bold text-ink">Your profile & guardrails</h1>
        <p className="mt-1 text-sm text-muted">
          Changes take effect immediately across Genie chat, MCP tools, and cart validation.
        </p>

        {savedMsg && (
          <div
            role="status"
            className="mt-4 rounded-lg border border-leaf/30 bg-leaf-soft p-3 text-xs font-medium text-leaf"
          >
            {savedMsg}
          </div>
        )}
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
              <label htmlFor="prof-name" className="block text-xs font-semibold text-ink">
                Name
              </label>
              <input
                id="prof-name"
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="prof-email" className="block text-xs font-semibold text-ink">
                Email
              </label>
              <input
                id="prof-email"
                type="email"
                disabled
                value={user?.email ?? ""}
                className="mt-1 w-full rounded-lg border border-line bg-cream px-3 py-2 text-sm text-muted"
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="prof-city" className="block text-xs font-semibold text-ink">
                City
              </label>
              <select
                id="prof-city"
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

            <div>
              <label htmlFor="prof-diet" className="block text-xs font-semibold text-ink">
                Diet
              </label>
              <select
                id="prof-diet"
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
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="prof-address" className="block text-xs font-semibold text-ink">
                Delivery address
              </label>
              <input
                id="prof-address"
                type="text"
                value={deliveryAddress}
                onChange={(e) => setDeliveryAddress(e.target.value)}
                placeholder="Street, area, landmark"
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>

            <div>
              <label htmlFor="prof-budget" className="block text-xs font-semibold text-ink">
                Default budget (₹)
              </label>
              <input
                id="prof-budget"
                type="number"
                min={1}
                value={defaultBudget}
                onChange={(e) => setDefaultBudget(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div>
            <label htmlFor="prof-lang" className="block text-xs font-semibold text-ink">
              Preferred assistant language
            </label>
            <select
              id="prof-lang"
              value={preferredLanguage}
              onChange={(e) =>
                setPreferredLanguage(e.target.value as LanguageType)
              }
              className="mt-1 w-full rounded-lg border border-line bg-cream/50 px-3 py-2 text-sm sm:w-64"
            >
              <option value="en">English</option>
              <option value="hinglish">Hinglish (Hindi + English)</option>
              <option value="hi">Hindi</option>
            </select>
          </div>

          <fieldset>
            <legend className="text-xs font-semibold text-ink">Allergens</legend>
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
            disabled={saving}
            className="rounded-lg bg-coral px-5 py-2.5 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save changes"}
          </button>
        </form>
      </div>
    </main>
  );
}
