import { AlertTriangle, Clock, ShieldCheck } from "lucide-react";

import type { CartItem, DietType } from "../types/api";

interface OrderConfirmationCardProps {
  restaurantName: string;
  items: CartItem[];
  totalAmount: number;
  etaMinutes: number;
  deliveryAddress: string;
  diet: DietType;
  allergens: string[];
  expiresAt?: string;
  requiresHighValueConfirm: boolean;
  highValueStepActive: boolean;
  submitting: boolean;
  error: string | null;
  onConfirm: () => void;
  onConfirmHighValue: () => void;
  onEditCart: () => void;
}

export function OrderConfirmationCard({
  restaurantName,
  items,
  totalAmount,
  etaMinutes,
  deliveryAddress,
  diet,
  allergens,
  expiresAt,
  requiresHighValueConfirm,
  highValueStepActive,
  submitting,
  error,
  onConfirm,
  onConfirmHighValue,
  onEditCart,
}: OrderConfirmationCardProps) {
  const expiryLabel = expiresAt
    ? new Date(expiresAt).toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      })
    : null;

  return (
    <section
      aria-label="Order preview and confirmation"
      className="rounded-xl border border-coral/30 bg-surface p-4 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-coral">
            {highValueStepActive
              ? "High-value confirmation required"
              : "Order preview"}
          </p>
          <h3 className="text-base font-semibold text-ink">{restaurantName}</h3>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-leaf-soft px-2.5 py-0.5 text-xs font-medium text-leaf">
          <Clock className="h-3.5 w-3.5" />
          ~{etaMinutes} mins (simulated)
        </span>
      </div>

      <ul className="my-3 space-y-1.5 text-sm">
        {items.map((item) => (
          <li key={item.id} className="flex items-center justify-between gap-2">
            <span className="text-ink">
              {item.quantity} × {item.dish_name}
            </span>
            <span className="font-medium text-ink">₹{item.line_total}</span>
          </li>
        ))}
      </ul>

      <div className="space-y-1 border-t border-line pt-2.5 text-xs text-muted">
        <div className="flex items-center justify-between text-sm font-semibold text-ink">
          <span>Total</span>
          <span>₹{totalAmount}</span>
        </div>
        <p>Deliver to: {deliveryAddress}</p>
        <p className="inline-flex items-center gap-1 text-leaf">
          <ShieldCheck className="h-3.5 w-3.5" />
          Checked against {diet} diet
          {allergens.length > 0 ? ` · excluding ${allergens.join(", ")}` : ""}
        </p>
        {expiryLabel && <p>Confirmation expires at {expiryLabel}</p>}
      </div>

      {requiresHighValueConfirm && (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            {highValueStepActive
              ? "This order exceeds ₹2,000. Please confirm explicitly to complete the high-value check and place your order."
              : "Orders above ₹2,000 require an additional high-value confirmation step after initial approval."}
          </p>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-2.5 text-xs font-medium text-red-600">
          {error}
        </p>
      )}

      <div className="mt-3.5 flex flex-wrap gap-2">
        {highValueStepActive ? (
          <button
            type="button"
            disabled={submitting}
            onClick={onConfirmHighValue}
            className="rounded-lg bg-coral px-4 py-2 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
          >
            {submitting ? "Placing order..." : "Confirm high-value order"}
          </button>
        ) : (
          <button
            type="button"
            disabled={submitting}
            onClick={onConfirm}
            className="rounded-lg bg-coral px-4 py-2 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
          >
            {submitting ? "Confirming..." : "Confirm order"}
          </button>
        )}
        <button
          type="button"
          disabled={submitting}
          onClick={onEditCart}
          className="rounded-lg border border-line px-4 py-2 text-sm font-medium text-ink hover:bg-cream disabled:opacity-50"
        >
          Edit cart
        </button>
      </div>
    </section>
  );
}
