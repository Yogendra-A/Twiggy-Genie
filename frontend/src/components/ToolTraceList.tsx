import { CheckCircle2, ChevronDown, ChevronRight, Loader2, XCircle } from "lucide-react";
import { useState } from "react";

import type { ToolTraceEntry } from "../types/api";

const TOOL_LABELS: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Checking menu & dietary eligibility",
  add_to_cart: "Adding dish to cart",
  update_cart_item: "Updating cart quantity",
  remove_cart_item: "Removing dish from cart",
  clear_cart: "Clearing cart",
  view_cart: "Checking current cart",
  preview_order: "Preparing order preview",
  confirm_high_value_order: "Verifying high-value confirmation",
  place_order: "Placing your order",
  track_order: "Checking order status",
  cancel_order: "Cancelling order",
};

function sanitizeSummary(entry: ToolTraceEntry): string {
  if (!entry.ok) {
    return entry.error?.message || entry.error_code || "Action could not be completed";
  }
  const out = entry.output as Record<string, unknown> | undefined;
  if (!out) return "Completed";

  if (entry.tool === "search_restaurants" && typeof out.total === "number") {
    return `Found ${out.total} matching restaurant${out.total === 1 ? "" : "s"}`;
  }
  if (entry.tool === "get_menu" && typeof out.total_dishes === "number") {
    return `Loaded ${out.total_dishes} eligible menu item${out.total_dishes === 1 ? "" : "s"}`;
  }
  if (
    (entry.tool === "add_to_cart" ||
      entry.tool === "update_cart_item" ||
      entry.tool === "remove_cart_item" ||
      entry.tool === "view_cart") &&
    typeof out.subtotal === "number"
  ) {
    return `Cart subtotal: ₹${out.subtotal}`;
  }
  if (entry.tool === "preview_order" && typeof out.total_amount === "number") {
    return `Preview ready: ₹${out.total_amount}`;
  }
  if (entry.tool === "place_order" && typeof out.order_code === "string") {
    return `Order ${out.order_code} placed`;
  }
  if (entry.tool === "track_order" && typeof out.status === "string") {
    return `Current status: ${out.status}`;
  }
  return "Completed";
}

export interface LiveToolTrace extends ToolTraceEntry {
  status: "running" | "success" | "error";
}

export function ToolTraceList({ traces }: { traces: LiveToolTrace[] }) {
  const [expanded, setExpanded] = useState(false);
  if (traces.length === 0) return null;

  return (
    <div className="mt-2 rounded-lg border border-line bg-cream/70 px-3 py-2 text-xs">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
        className="flex w-full items-center justify-between font-medium text-muted hover:text-ink"
      >
        <span>
          {traces.length} tool step{traces.length === 1 ? "" : "s"}
        </span>
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5" />
        )}
      </button>

      {expanded && (
        <ul className="mt-2 space-y-1.5 border-t border-line pt-2">
          {traces.map((t, i) => (
            <li key={`${t.tool}-${i}`} className="flex items-start gap-2">
              {t.status === "running" && (
                <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-coral" />
              )}
              {t.status === "success" && (
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-leaf" />
              )}
              {t.status === "error" && (
                <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5 font-medium text-ink">
                  <span>{TOOL_LABELS[t.tool] ?? t.tool}</span>
                  <span className="rounded bg-surface px-1.5 py-0.5 text-[11px] text-muted">
                    {t.tool}
                  </span>
                  {typeof t.duration_ms === "number" && (
                    <span className="text-[11px] text-muted">
                      {t.duration_ms}ms
                    </span>
                  )}
                </div>
                <p className="text-muted">
                  {t.status === "running" ? "In progress..." : sanitizeSummary(t)}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
