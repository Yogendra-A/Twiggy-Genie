import { ArrowRight, ShieldCheck, Sparkles, UtensilsCrossed } from "lucide-react";
import { Link } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

export function LandingPage() {
  const { token } = useAuth();

  return (
    <main className="mx-auto max-w-6xl px-4 py-12 sm:px-6 lg:py-20">
      <div className="grid items-center gap-12 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <p className="inline-flex items-center gap-1.5 rounded-full border border-coral/25 bg-coral-soft px-3 py-1 text-xs font-semibold text-coral">
            <Sparkles className="h-3.5 w-3.5" />
            AI Food Ordering with Verified Guardrails
          </p>
          <h1 className="mt-4 text-4xl font-bold tracking-tight text-ink sm:text-5xl">
            Order food that respects every diet, allergy, and budget.
          </h1>
          <p className="mt-4 max-w-xl text-base leading-relaxed text-muted sm:text-lg">
            Twiggy Genie pairs a multi-turn conversational assistant with deterministic
            backend checks across 120 restaurants and 3,000 dishes in six Indian cities.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Link
              to={token ? "/app" : "/register"}
              className="inline-flex items-center gap-2 rounded-xl bg-coral px-5 py-3 text-sm font-semibold text-white shadow-sm hover:bg-coral-hover"
            >
              {token ? "Open Genie Workspace" : "Start ordering"}
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              to={token ? "/explore" : "/login"}
              className="rounded-xl border border-line bg-surface px-5 py-3 text-sm font-semibold text-ink hover:bg-cream"
            >
              {token ? "Explore restaurants" : "Sign in"}
            </Link>
          </div>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <div className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
            <div className="flex items-start gap-3">
              <div className="rounded-lg bg-leaf-soft p-2 text-leaf">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-ink">
                  Server-enforced dietary & allergen safety
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-muted">
                  Supports veg, eggetarian, non-veg, and strict Jain profiles with
                  canonical allergen checks at search, cart, preview, and placement.
                </p>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
            <div className="flex items-start gap-3">
              <div className="rounded-lg bg-coral-soft p-2 text-coral">
                <UtensilsCrossed className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-ink">
                  Explicit confirmation & live tracking
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-muted">
                  Every order requires an expiring, cart-bound preview confirmation—plus
                  a second challenge above ₹2,000—and streams live status updates.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
