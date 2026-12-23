import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { ApiError, apiClient } from "../api/client";
import { OrderTimeline } from "../components/OrderTimeline";
import type { OrderResponse } from "../types/api";

export function OrderDetailPage() {
  const { orderId } = useParams<{ orderId: string }>();
  const [order, setOrder] = useState<OrderResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!orderId) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    void (async () => {
      try {
        await apiClient.streamOrderEvents(
          orderId,
          (ev) => {
            if (ev.event === "order_snapshot") {
              setOrder(ev.data as OrderResponse);
              setLoading(false);
            } else if (ev.event === "order_status") {
              const payload = ev.data as { order?: OrderResponse };
              if (payload.order) {
                setOrder(payload.order);
              }
            }
          },
          controller.signal
        );
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err instanceof ApiError ? err.message : "Unable to load order tracking"
          );
          setLoading(false);
        }
      }
    })();

    return () => {
      controller.abort();
    };
  }, [orderId]);

  const handleCancel = async () => {
    if (!order) return;
    setCancelling(true);
    setError(null);
    try {
      const updated = await apiClient.cancelOrder(order.id, "Cancelled by user");
      setOrder(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to cancel order");
    } finally {
      setCancelling(false);
    }
  };

  if (loading) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-8 text-sm text-muted sm:px-6">
        Connecting to live order tracking...
      </main>
    );
  }

  if (!order) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
        <p className="text-sm text-red-700">{error ?? "Order not found."}</p>
        <Link to="/orders" className="mt-3 inline-block text-sm font-semibold text-coral">
          ← Back to orders
        </Link>
      </main>
    );
  }

  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";

  return (
    <main className="mx-auto max-w-3xl space-y-5 px-4 py-8 sm:px-6">
      <Link
        to="/orders"
        className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted hover:text-ink"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to orders
      </Link>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      <OrderTimeline order={order} />

      <div className="rounded-2xl border border-line bg-surface p-5">
        <h2 className="text-sm font-semibold text-ink">Order summary</h2>
        <ul className="mt-3 space-y-1.5 text-sm">
          {order.items.map((item) => (
            <li key={item.dish_id} className="flex justify-between">
              <span>
                {item.quantity} × {item.dish_name}
              </span>
              <span className="font-medium">₹{item.line_total}</span>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex justify-between border-t border-line pt-3 text-sm font-semibold">
          <span>Total</span>
          <span>₹{order.total_amount}</span>
        </div>
        <p className="mt-2 text-xs text-muted">
          Delivering to: {order.delivery_address} · Estimated ~{order.eta_minutes} mins (simulated)
        </p>

        {canCancel && (
          <button
            type="button"
            disabled={cancelling}
            onClick={() => void handleCancel()}
            className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-xs font-semibold text-red-700 hover:bg-red-100 disabled:opacity-50"
          >
            {cancelling ? "Cancelling..." : "Cancel order"}
          </button>
        )}
      </div>
    </main>
  );
}
