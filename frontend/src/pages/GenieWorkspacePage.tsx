import { History, Plus, Send, ShoppingBag, X } from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";

import { ApiError, apiClient } from "../api/client";
import { CartPanel } from "../components/CartPanel";
import { OrderConfirmationCard } from "../components/OrderConfirmationCard";
import { OrderTimeline } from "../components/OrderTimeline";
import { SafeMarkdown } from "../components/SafeMarkdown";
import { ToolTraceList, type LiveToolTrace } from "../components/ToolTraceList";
import { useAuth } from "../context/AuthContext";
import type {
  CartResponse,
  ChatActionType,
  ConversationStage,
  ConversationSummary,
  OrderResponse,
  PendingConfirmationSummary,
} from "../types/api";

interface UIMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  traces?: LiveToolTrace[];
}

const SUGGESTION_CHIPS = [
  "Find spicy vegetarian food under ₹300",
  "Something without peanuts",
  "Show my cart",
  "Track my order",
];

export function GenieWorkspacePage() {
  const { user } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [stage, setStage] = useState<ConversationStage>("BROWSING");
  const [messages, setMessages] = useState<UIMessage[]>([]);
  const [pendingConf, setPendingConf] = useState<PendingConfirmationSummary | null>(
    null
  );
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [activeOrder, setActiveOrder] = useState<OrderResponse | null>(null);

  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [cartBusy, setCartBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [mobileHistoryOpen, setMobileHistoryOpen] = useState(false);
  const [mobileCartOpen, setMobileCartOpen] = useState(false);

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const userNearBottomRef = useRef(true);
  const orderStreamAbortRef = useRef<AbortController | null>(null);

  const handleScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    userNearBottomRef.current = distanceFromBottom < 80;
  };

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (el && userNearBottomRef.current) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, pendingConf, activeOrder]);

  const startOrderTrackingStream = useCallback((orderId: string) => {
    orderStreamAbortRef.current?.abort();
    const controller = new AbortController();
    orderStreamAbortRef.current = controller;

    void (async () => {
      try {
        await apiClient.streamOrderEvents(
          orderId,
          (ev) => {
            if (ev.event === "order_snapshot") {
              setActiveOrder(ev.data as OrderResponse);
            } else if (ev.event === "order_status") {
              const payload = ev.data as { order?: OrderResponse };
              if (payload.order) {
                setActiveOrder(payload.order);
              }
            }
          },
          controller.signal
        );
      } catch {
        // Stream closed or aborted
      }
    })();
  }, []);

  useEffect(() => {
    return () => {
      orderStreamAbortRef.current?.abort();
    };
  }, []);

  const loadConversation = useCallback(async (convId: string) => {
    setError(null);
    const detail = await apiClient.getConversation(convId);
    setActiveConvId(detail.id);
    setStage(detail.stage);
    setPendingConf(detail.pending_confirmation);
    setMessages(
      detail.messages
        .filter((m) => m.role === "user" || m.role === "assistant")
        .map((m) => ({
          id: m.id,
          role: m.role as "user" | "assistant",
          content: m.content,
          traces: (m.tool_calls ?? []).map((t) => ({
            ...t,
            status: t.ok ? "success" : "error",
          })),
        }))
    );
  }, []);

  const bootstrap = useCallback(async () => {
    try {
      const [convList, cartRes] = await Promise.all([
        apiClient.listConversations(),
        apiClient.getCart(),
      ]);
      setCart(cartRes);
      setConversations(convList.items);
      if (convList.items.length > 0) {
        await loadConversation(convList.items[0].id);
      } else {
        const created = await apiClient.createConversation("New Order");
        setConversations([created]);
        setActiveConvId(created.id);
      }
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to initialize workspace"
      );
    }
  }, [loadConversation]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  const handleNewConversation = async () => {
    if (streaming) return;
    setError(null);
    const created = await apiClient.createConversation("New Order");
    setConversations((prev) => [created, ...prev]);
    setActiveConvId(created.id);
    setStage("BROWSING");
    setMessages([]);
    setPendingConf(null);
    setActiveOrder(null);
    setMobileHistoryOpen(false);
  };

  const sendMessage = async (
    text: string,
    action: ChatActionType | null = null
  ) => {
    if (!activeConvId || !text.trim() || streaming) return;

    setError(null);
    setStreaming(true);
    userNearBottomRef.current = true;

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text },
      { id: assistantMsgId, role: "assistant", content: "", traces: [] },
    ]);

    try {
      await apiClient.streamChatMessage(
        activeConvId,
        { message: text, action },
        (ev) => {
          if (ev.event === "tool_call") {
            const d = ev.data as { tool: string };
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      traces: [
                        ...(m.traces ?? []),
                        { tool: d.tool, ok: true, status: "running" },
                      ],
                    }
                  : m
              )
            );
          } else if (ev.event === "tool_result") {
            const d = ev.data as {
              tool: string;
              ok: boolean;
              output?: unknown;
              error?: { code: string; message: string };
            };
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantMsgId) return m;
                const traces = [...(m.traces ?? [])];
                const idx = traces.findIndex(
                  (t) => t.tool === d.tool && t.status === "running"
                );
                const updated: LiveToolTrace = {
                  tool: d.tool,
                  ok: d.ok,
                  output: d.output,
                  error: d.error,
                  status: d.ok ? "success" : "error",
                };
                if (idx !== -1) traces[idx] = updated;
                else traces.push(updated);
                return { ...m, traces };
              })
            );
          } else if (ev.event === "cart_updated") {
            const d = ev.data as { cart?: CartResponse };
            if (d.cart) setCart(d.cart);
            setPendingConf(null);
          } else if (ev.event === "confirmation_required") {
            const d = ev.data as {
              preview?: {
                confirmation_id: string;
                total_amount: number;
                requires_high_value_confirm: boolean;
                high_value_challenge_token?: string | null;
                delivery_address: string;
                estimated_eta: { eta_minutes: number };
                expires_at: string;
              };
            };
            if (d.preview) {
              setPendingConf({
                confirmation_id: d.preview.confirmation_id,
                total_amount: d.preview.total_amount,
                requires_high_value_confirm: d.preview.requires_high_value_confirm,
                high_value_challenge_token: d.preview.high_value_challenge_token,
                delivery_address: d.preview.delivery_address,
                eta_minutes: d.preview.estimated_eta.eta_minutes,
                expires_at: d.preview.expires_at,
              });
            }
          } else if (ev.event === "order_placed") {
            const d = ev.data as { order?: OrderResponse };
            if (d.order) {
              setActiveOrder(d.order);
              setPendingConf(null);
              setCart(null);
              startOrderTrackingStream(d.order.id);
            }
          } else if (ev.event === "text_delta") {
            const d = ev.data as { delta?: string };
            if (d.delta) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? { ...m, content: m.content + d.delta }
                    : m
                )
              );
            }
          } else if (ev.event === "error") {
            const d = ev.data as { message?: string };
            setError(d.message ?? "Streaming error occurred");
          } else if (ev.event === "done") {
            const d = ev.data as { stage?: ConversationStage };
            if (d.stage) {
              setStage(d.stage);
              if (
                d.stage !== "AWAITING_ORDER_CONFIRMATION" &&
                d.stage !== "AWAITING_HIGH_VALUE_CONFIRMATION"
              ) {
                setPendingConf(null);
              }
            }
          }
        }
      );

      // Sync persisted cart and conversation metadata after turn finishes
      const [refreshedCart, refreshedList] = await Promise.all([
        apiClient.getCart(),
        apiClient.listConversations(),
      ]);
      setCart(refreshedCart);
      setConversations(refreshedList.items);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Connection interrupted. Reloading conversation state..."
      );
      if (activeConvId) {
        await loadConversation(activeConvId);
        setCart(await apiClient.getCart());
      }
    } finally {
      setStreaming(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || streaming) return;
    setInput("");
    void sendMessage(text);
  };

  const handleCartMutation = async (fn: () => Promise<CartResponse>) => {
    setCartBusy(true);
    setError(null);
    try {
      const updated = await fn();
      setCart(updated);
      setPendingConf(null);
      if (stage === "AWAITING_ORDER_CONFIRMATION" || stage === "AWAITING_HIGH_VALUE_CONFIRMATION") {
        setStage("CART_EDITING");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update cart");
    } finally {
      setCartBusy(false);
    }
  };

  return (
    <div className="mx-auto flex h-[calc(100vh-57px)] max-w-7xl overflow-hidden">
      {/* Left Sidebar: Conversations (Desktop) */}
      <aside
        aria-label="Conversations"
        className="hidden w-64 shrink-0 flex-col border-r border-line bg-surface p-3 lg:flex"
      >
        <button
          type="button"
          onClick={() => void handleNewConversation()}
          disabled={streaming}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-coral px-3 py-2.5 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
        >
          <Plus className="h-4 w-4" />
          New conversation
        </button>

        <div className="mt-4 flex-1 space-y-1 overflow-y-auto">
          {conversations.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => void loadConversation(c.id)}
              className={`w-full rounded-lg px-3 py-2 text-left text-xs transition-colors ${
                c.id === activeConvId
                  ? "bg-coral-soft font-semibold text-coral"
                  : "text-ink hover:bg-cream"
              }`}
            >
              <p className="truncate">{c.title}</p>
              <p className="mt-0.5 text-[11px] text-muted">
                {c.stage.replace(/_/g, " ")}
              </p>
            </button>
          ))}
        </div>
      </aside>

      {/* Center Panel: Chat */}
      <section className="flex min-w-0 flex-1 flex-col bg-cream">
        {/* Mobile Sub-bar */}
        <div className="flex items-center justify-between border-b border-line bg-surface px-4 py-2 lg:hidden">
          <button
            type="button"
            onClick={() => setMobileHistoryOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 text-xs font-medium text-ink"
          >
            <History className="h-3.5 w-3.5" />
            Chats
          </button>
          <span className="text-xs font-medium text-muted">
            {stage.replace(/_/g, " ")}
          </span>
          <button
            type="button"
            onClick={() => setMobileCartOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2.5 py-1 text-xs font-medium text-ink"
          >
            <ShoppingBag className="h-3.5 w-3.5" />
            Cart ({cart?.item_count ?? 0})
          </button>
        </div>

        {mobileHistoryOpen && (
          <div className="border-b border-line bg-surface p-3 lg:hidden">
            <button
              type="button"
              onClick={() => void handleNewConversation()}
              className="mb-2 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-coral px-3 py-2 text-xs font-semibold text-white"
            >
              <Plus className="h-3.5 w-3.5" />
              New conversation
            </button>
            <div className="max-h-40 space-y-1 overflow-y-auto">
              {conversations.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => {
                    void loadConversation(c.id);
                    setMobileHistoryOpen(false);
                  }}
                  className={`w-full rounded-lg px-2.5 py-1.5 text-left text-xs ${
                    c.id === activeConvId
                      ? "bg-coral-soft font-semibold text-coral"
                      : "text-ink"
                  }`}
                >
                  {c.title}
                </button>
              ))}
            </div>
          </div>
        )}

        <div
          ref={scrollContainerRef}
          onScroll={handleScroll}
          className="flex-1 space-y-4 overflow-y-auto px-4 py-5 sm:px-6"
        >
          {messages.length === 0 && (
            <div className="mx-auto max-w-xl rounded-2xl border border-line bg-surface p-6 text-center shadow-sm">
              <h1 className="text-lg font-bold text-ink">
                What are you craving today?
              </h1>
              <p className="mt-1 text-xs text-muted">
                Every suggestion is checked against your {user?.diet} profile
                {user && user.allergens.length > 0
                  ? ` and excludes ${user.allergens.join(", ")}`
                  : ""}
                .
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                {SUGGESTION_CHIPS.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    disabled={streaming}
                    onClick={() => void sendMessage(chip)}
                    className="rounded-full border border-line bg-cream px-3 py-1.5 text-xs font-medium text-ink hover:border-coral hover:text-coral"
                  >
                    {chip}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${
                msg.role === "user" ? "justify-end" : "justify-start"
              }`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-3 sm:max-w-[75%] ${
                  msg.role === "user"
                    ? "bg-coral text-white"
                    : "border border-line bg-surface text-ink shadow-sm"
                }`}
              >
                {msg.role === "user" ? (
                  <p className="text-sm leading-relaxed">{msg.content}</p>
                ) : (
                  <>
                    {msg.content ? (
                      <SafeMarkdown content={msg.content} />
                    ) : (
                      <p className="text-xs text-muted">Thinking...</p>
                    )}
                    {msg.traces && msg.traces.length > 0 && (
                      <ToolTraceList traces={msg.traces} />
                    )}
                  </>
                )}
              </div>
            </div>
          ))}

          {pendingConf &&
            (stage === "AWAITING_ORDER_CONFIRMATION" ||
              stage === "AWAITING_HIGH_VALUE_CONFIRMATION") &&
            cart &&
            user && (
              <div className="max-w-lg">
                <OrderConfirmationCard
                  restaurantName={cart.restaurant_name ?? cart.restaurant_id ?? "Restaurant"}
                  items={cart.items}
                  totalAmount={pendingConf.total_amount}
                  etaMinutes={pendingConf.eta_minutes}
                  deliveryAddress={pendingConf.delivery_address}
                  diet={user.diet}
                  allergens={user.allergens}
                  expiresAt={pendingConf.expires_at}
                  requiresHighValueConfirm={pendingConf.requires_high_value_confirm}
                  highValueStepActive={stage === "AWAITING_HIGH_VALUE_CONFIRMATION"}
                  submitting={streaming}
                  error={error}
                  onConfirm={() => void sendMessage("yes", "confirm_order")}
                  onConfirmHighValue={() =>
                    void sendMessage("yes", "confirm_high_value")
                  }
                  onEditCart={() =>
                    void sendMessage("cancel", "cancel_confirmation")
                  }
                />
              </div>
            )}

          {activeOrder && (
            <div className="max-w-lg">
              <OrderTimeline order={activeOrder} />
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700"
            >
              {error}
            </div>
          )}
        </div>

        <form
          onSubmit={handleSubmit}
          className="border-t border-line bg-surface p-3 sm:px-6"
        >
          <div className="flex items-center gap-2">
            <label htmlFor="chat-input" className="sr-only">
              Message Twiggy Genie
            </label>
            <input
              id="chat-input"
              type="text"
              value={input}
              disabled={streaming}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask for dishes, edit cart ('make it two'), or say 'order this'..."
              className="min-w-0 flex-1 rounded-xl border border-line bg-cream/60 px-4 py-2.5 text-sm text-ink disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={streaming || !input.trim()}
              aria-label="Send message"
              className="inline-flex h-10 items-center justify-center rounded-xl bg-coral px-4 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
            </button>
          </div>
        </form>
      </section>

      {/* Right Sidebar: Live Cart & Profile (Desktop) */}
      <aside
        aria-label="Live cart and guardrails"
        className="hidden w-80 shrink-0 flex-col gap-4 overflow-y-auto border-l border-line bg-cream/60 p-4 lg:flex"
      >
        {user && (
          <div className="rounded-xl border border-line bg-surface p-4 text-xs">
            <p className="font-semibold text-ink">Active guardrails</p>
            <p className="mt-1 text-muted">
              Diet: <strong className="text-ink">{user.diet}</strong> · City:{" "}
              <strong className="text-ink">{user.city}</strong>
            </p>
            <p className="mt-0.5 text-muted">
              Allergens:{" "}
              <strong className="text-ink">
                {user.allergens.length > 0 ? user.allergens.join(", ") : "none"}
              </strong>
            </p>
            {user.default_budget && (
              <p className="mt-0.5 text-muted">
                Default budget: <strong className="text-ink">₹{user.default_budget}</strong>
              </p>
            )}
          </div>
        )}

        <CartPanel
          cart={cart}
          busy={cartBusy || streaming}
          onUpdateQty={(id, q) =>
            void handleCartMutation(() => apiClient.updateCartItem(id, q))
          }
          onRemoveItem={(id) =>
            void handleCartMutation(() => apiClient.removeCartItem(id))
          }
          onClearCart={() => void handleCartMutation(() => apiClient.clearCart())}
          onReviewOrder={() => void sendMessage("Preview my order")}
        />
      </aside>

      {/* Mobile Cart Drawer */}
      {mobileCartOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Cart drawer"
          className="fixed inset-0 z-40 flex justify-end bg-ink/40 lg:hidden"
        >
          <div className="flex h-full w-80 max-w-full flex-col bg-cream p-4 shadow-xl">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-bold text-ink">Your Cart</h2>
              <button
                type="button"
                aria-label="Close cart drawer"
                onClick={() => setMobileCartOpen(false)}
                className="rounded-lg border border-line p-1.5 text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <CartPanel
              cart={cart}
              busy={cartBusy || streaming}
              onUpdateQty={(id, q) =>
                void handleCartMutation(() => apiClient.updateCartItem(id, q))
              }
              onRemoveItem={(id) =>
                void handleCartMutation(() => apiClient.removeCartItem(id))
              }
              onClearCart={() =>
                void handleCartMutation(() => apiClient.clearCart())
              }
              onReviewOrder={() => {
                setMobileCartOpen(false);
                void sendMessage("Preview my order");
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
