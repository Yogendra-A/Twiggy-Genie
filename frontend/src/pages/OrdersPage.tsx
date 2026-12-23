import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError, apiClient } from "../api/client";
import type { OrderResponse } from "../types/api";

export function OrdersPage() {
  const [orders, setOrders] = useState<OrderResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await apiClient.listOrders();
        if (active) setOrders(res.items);
      } catch (err) {
        if (active) {
          setError(err instanceof ApiError ? err.message : "Failed to load orders");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <main className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-bold text-ink">Your orders</h1>
      <p className="mt-1 text-sm text-muted">
        Select an order to view its live simulated delivery timeline.
      </p>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          {error}
        </div>
      )}

      {loading ? (
        <p className="mt-6 text-sm text-muted">Loading orders...</p>
      ) : orders.length === 0 ? (
        <div className="mt-6 rounded-2xl border border-line bg-surface p-8 text-center">
          <p className="text-sm font-medium text-ink">No orders yet</p>
          <Link
            to="/app"
            className="mt-3 inline-block rounded-lg bg-coral px-4 py-2 text-xs font-semibold text-white hover:bg-coral-hover"
          >
            Start ordering with Genie
          </Link>
        </div>
      ) : (
        <div className="mt-6 space-y-3">
          {orders.map((o) => (
            <Link
              key={o.id}
              to={`/orders/${o.id}`}
              className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface p-4 shadow-sm hover:border-coral/40"
            >
              <div>
                <p className="text-xs font-medium text-muted">
                  {o.order_code} · {new Date(o.created_at).toLocaleString()}
                </p>
                <h2 className="text-base font-semibold text-ink">
                  {o.restaurant_name}
                </h2>
                <p className="mt-0.5 text-xs text-muted">
                  {o.items.map((i) => `${i.quantity}× ${i.dish_name}`).join(", ")}
                </p>
              </div>
              <div className="text-right">
                <span className="inline-block rounded-full bg-coral-soft px-2.5 py-0.5 text-xs font-semibold text-coral">
                  {o.status.replace(/_/g, " ")}
                </span>
                <p className="mt-1 text-sm font-semibold text-ink">₹{o.total_amount}</p>
              </div>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
