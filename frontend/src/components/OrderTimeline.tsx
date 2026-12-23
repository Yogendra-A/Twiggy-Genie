import { CheckCircle2, Circle, XCircle } from "lucide-react";

import type { OrderResponse, OrderStatus } from "../types/api";

const ORDERED_STAGES: { key: OrderStatus; label: string }[] = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "Out for delivery" },
  { key: "DELIVERED", label: "Delivered" },
];

export function OrderTimeline({ order }: { order: OrderResponse }) {
  const eventMap = new Map(order.status_events.map((e) => [e.status, e]));
  const isCancelled = order.status === "CANCELLED";

  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5">
        <div>
          <p className="text-xs font-medium text-muted">Order {order.order_code}</p>
          <h3 className="text-sm font-semibold text-ink">{order.restaurant_name}</h3>
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
            isCancelled
              ? "bg-red-50 text-red-700"
              : order.status === "DELIVERED"
              ? "bg-leaf-soft text-leaf"
              : "bg-coral-soft text-coral"
          }`}
        >
          {order.status.replace(/_/g, " ")}
        </span>
      </div>

      <ol className="mt-3 space-y-2.5" aria-label="Order lifecycle timeline">
        {ORDERED_STAGES.map((stage) => {
          const ev = eventMap.get(stage.key);
          const done = Boolean(ev);
          return (
            <li key={stage.key} className="flex items-start gap-2.5 text-xs">
              {done ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-leaf" />
              ) : (
                <Circle className="mt-0.5 h-4 w-4 shrink-0 text-line" />
              )}
              <div className="flex flex-1 items-center justify-between gap-2">
                <span className={done ? "font-medium text-ink" : "text-muted"}>
                  {stage.label}
                </span>
                {ev && (
                  <span className="text-muted">
                    {new Date(ev.created_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                      second: "2-digit",
                    })}
                  </span>
                )}
              </div>
            </li>
          );
        })}

        {isCancelled && (
          <li className="flex items-start gap-2.5 text-xs text-red-700">
            <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <div className="flex flex-1 items-center justify-between gap-2">
              <span className="font-medium">
                Cancelled
                {eventMap.get("CANCELLED")?.note
                  ? ` — ${eventMap.get("CANCELLED")?.note}`
                  : ""}
              </span>
              {eventMap.get("CANCELLED") && (
                <span>
                  {new Date(
                    eventMap.get("CANCELLED")!.created_at
                  ).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                    second: "2-digit",
                  })}
                </span>
              )}
            </div>
          </li>
        )}
      </ol>
    </div>
  );
}
