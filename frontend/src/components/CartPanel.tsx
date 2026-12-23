import { Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";

import type { CartResponse } from "../types/api";

interface CartPanelProps {
  cart: CartResponse | null;
  busy: boolean;
  onUpdateQty: (itemId: string, quantity: number) => void;
  onRemoveItem: (itemId: string) => void;
  onClearCart: () => void;
  onReviewOrder: () => void;
}

export function CartPanel({
  cart,
  busy,
  onUpdateQty,
  onRemoveItem,
  onClearCart,
  onReviewOrder,
}: CartPanelProps) {
  if (!cart || cart.items.length === 0) {
    return (
      <div className="rounded-xl border border-line bg-surface p-4 text-center">
        <ShoppingBag className="mx-auto h-7 w-7 text-muted" />
        <p className="mt-2 text-sm font-medium text-ink">Your cart is empty</p>
        <p className="mt-1 text-xs text-muted">
          Ask Genie or browse restaurants to add eligible dishes.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex items-center justify-between border-b border-line pb-2.5">
        <div>
          <p className="text-xs text-muted">Active cart</p>
          <h3 className="text-sm font-semibold text-ink">
            {cart.restaurant_name ?? cart.restaurant_id}
          </h3>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={onClearCart}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-muted hover:bg-cream hover:text-red-600 disabled:opacity-50"
        >
          <Trash2 className="h-3.5 w-3.5" />
          Clear
        </button>
      </div>

      <ul className="my-3 space-y-2.5">
        {cart.items.map((item) => (
          <li
            key={item.id}
            className="flex items-center justify-between gap-2 text-sm"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium text-ink">{item.dish_name}</p>
              <p className="text-xs text-muted">₹{item.unit_price} each</p>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                aria-label={`Decrease ${item.dish_name} quantity`}
                disabled={busy}
                onClick={() =>
                  item.quantity > 1
                    ? onUpdateQty(item.id, item.quantity - 1)
                    : onRemoveItem(item.id)
                }
                className="flex h-7 w-7 items-center justify-center rounded-md border border-line text-ink hover:bg-cream disabled:opacity-50"
              >
                <Minus className="h-3.5 w-3.5" />
              </button>
              <span className="w-6 text-center text-xs font-semibold text-ink">
                {item.quantity}
              </span>
              <button
                type="button"
                aria-label={`Increase ${item.dish_name} quantity`}
                disabled={busy}
                onClick={() => onUpdateQty(item.id, item.quantity + 1)}
                className="flex h-7 w-7 items-center justify-center rounded-md border border-line text-ink hover:bg-cream disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>
            <span className="w-14 text-right text-xs font-semibold text-ink">
              ₹{item.line_total}
            </span>
          </li>
        ))}
      </ul>

      {cart.budget_status.is_over_budget && cart.budget_status.warning && (
        <div
          role="status"
          className="mb-3 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900"
        >
          {cart.budget_status.warning}
        </div>
      )}

      <div className="flex items-center justify-between border-t border-line pt-2.5 text-sm font-semibold text-ink">
        <span>Subtotal</span>
        <span>₹{cart.subtotal}</span>
      </div>

      <button
        type="button"
        disabled={busy}
        onClick={onReviewOrder}
        className="mt-3 w-full rounded-lg bg-coral px-4 py-2 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
      >
        Review order
      </button>
    </div>
  );
}
