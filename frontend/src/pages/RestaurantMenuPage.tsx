import { ArrowLeft, Clock, Flame, ShieldAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError, apiClient } from "../api/client";
import { CartPanel } from "../components/CartPanel";
import { OrderConfirmationCard } from "../components/OrderConfirmationCard";
import { useAuth } from "../context/AuthContext";
import type {
  CartResponse,
  PreviewOrderResponse,
  RestaurantMenuResponse,
} from "../types/api";

export function RestaurantMenuPage() {
  const { restaurantId } = useParams<{ restaurantId: string }>();
  const { user } = useAuth();
  const navigate = useNavigate();

  const [menu, setMenu] = useState<RestaurantMenuResponse | null>(null);
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [preview, setPreview] = useState<PreviewOrderResponse | null>(null);
  const [highValueStep, setHighValueStep] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [orderError, setOrderError] = useState<string | null>(null);
  const [replacePromptDish, setReplacePromptDish] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!restaurantId) return;
    setLoading(true);
    setError(null);
    try {
      const [menuRes, cartRes] = await Promise.all([
        apiClient.getRestaurantMenu(restaurantId),
        apiClient.getCart(),
      ]);
      setMenu(menuRes);
      setCart(cartRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load menu");
    } finally {
      setLoading(false);
    }
  }, [restaurantId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleAdd = async (dishId: string, replaceCart = false) => {
    setBusy(true);
    setError(null);
    setPreview(null);
    setHighValueStep(false);
    try {
      const updated = await apiClient.addToCart({
        dish_id: dishId,
        quantity: 1,
        replace_cart: replaceCart,
      });
      setCart(updated);
      setReplacePromptDish(null);
    } catch (err) {
      if (err instanceof ApiError && err.code === "MIXED_RESTAURANT_CART") {
        setReplacePromptDish(dishId);
      } else {
        setError(err instanceof ApiError ? err.message : "Could not add dish");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateQty = async (itemId: string, quantity: number) => {
    setBusy(true);
    setPreview(null);
    setHighValueStep(false);
    try {
      setCart(await apiClient.updateCartItem(itemId, quantity));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update cart");
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveItem = async (itemId: string) => {
    setBusy(true);
    setPreview(null);
    setHighValueStep(false);
    try {
      setCart(await apiClient.removeCartItem(itemId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to remove item");
    } finally {
      setBusy(false);
    }
  };

  const handleClearCart = async () => {
    setBusy(true);
    setPreview(null);
    setHighValueStep(false);
    try {
      setCart(await apiClient.clearCart());
    } finally {
      setBusy(false);
    }
  };

  const handleReviewOrder = async () => {
    setBusy(true);
    setOrderError(null);
    setHighValueStep(false);
    try {
      const prev = await apiClient.previewOrder();
      setPreview(prev);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to preview order");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmOrder = async () => {
    if (!preview) return;
    if (preview.requires_high_value_confirm && !highValueStep) {
      setHighValueStep(true);
      return;
    }
    setBusy(true);
    setOrderError(null);
    try {
      const order = await apiClient.placeOrder({
        confirmation_token: preview.confirmation_token,
      });
      navigate(`/orders/${order.id}`);
    } catch (err) {
      setOrderError(err instanceof ApiError ? err.message : "Order placement failed");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmHighValue = async () => {
    if (!preview || !preview.high_value_challenge_token) return;
    setBusy(true);
    setOrderError(null);
    try {
      await apiClient.confirmHighValueOrder({
        confirmation_token: preview.confirmation_token,
        challenge_token: preview.high_value_challenge_token,
      });
      const order = await apiClient.placeOrder({
        confirmation_token: preview.confirmation_token,
      });
      navigate(`/orders/${order.id}`);
    } catch (err) {
      setOrderError(err instanceof ApiError ? err.message : "High-value confirmation failed");
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <main className="mx-auto max-w-7xl px-4 py-8 text-sm text-muted sm:px-6">
        Loading menu...
      </main>
    );
  }

  if (!menu) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
        <p className="text-sm text-red-700">{error ?? "Restaurant not found."}</p>
        <Link to="/explore" className="mt-3 inline-block text-sm font-semibold text-coral">
          ← Back to Explore
        </Link>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      <Link
        to="/explore"
        className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted hover:text-ink"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to restaurants
      </Link>

      <div className="mt-4 grid gap-6 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-8">
          <div className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <span className="text-xs font-medium text-muted">
                  {menu.restaurant.id} · {menu.restaurant.city} · {menu.restaurant.cuisine}
                </span>
                <h1 className="mt-0.5 text-2xl font-bold text-ink">
                  {menu.restaurant.name}
                </h1>
              </div>
              <span
                className={`rounded-full px-3 py-1 text-xs font-semibold ${
                  menu.restaurant.is_open
                    ? "bg-leaf-soft text-leaf"
                    : "bg-red-50 text-red-700"
                }`}
              >
                {menu.restaurant.is_open ? "Open" : "Closed"}
              </span>
            </div>
            <p className="mt-2 text-xs text-muted">
              {menu.restaurant.untrusted_description}
            </p>
            <p className="mt-3 inline-flex items-center gap-1 text-xs text-muted">
              <Clock className="h-3.5 w-3.5" />
              Estimated delivery ~{menu.restaurant.estimated_eta.eta_minutes} mins (simulated)
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700"
            >
              {error}
            </div>
          )}

          {replacePromptDish && (
            <div
              role="alertdialog"
              aria-label="Replace existing cart confirmation"
              className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950"
            >
              <p className="font-semibold">Replace your current cart?</p>
              <p className="mt-1 text-xs">
                Your cart already contains items from {cart?.restaurant_name ?? cart?.restaurant_id}.
                Adding from {menu.restaurant.name} requires clearing your previous cart.
              </p>
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleAdd(replacePromptDish, true)}
                  className="rounded-lg bg-coral px-3 py-1.5 text-xs font-semibold text-white hover:bg-coral-hover"
                >
                  Replace cart
                </button>
                <button
                  type="button"
                  onClick={() => setReplacePromptDish(null)}
                  className="rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink"
                >
                  Keep existing cart
                </button>
              </div>
            </div>
          )}

          <div className="space-y-3">
            {menu.dishes.map((dish) => (
              <div
                key={dish.id}
                className={`flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4 ${
                  dish.eligible
                    ? "border-line bg-surface"
                    : "border-line/60 bg-cream/60 opacity-75"
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[11px] font-medium text-muted">
                      {dish.id}
                    </span>
                    <h2 className="text-sm font-semibold text-ink">{dish.name}</h2>
                    <span className="rounded bg-cream px-1.5 py-0.5 text-[11px] font-medium text-ink">
                      {dish.veg_type}
                    </span>
                    {dish.jain_friendly && (
                      <span className="rounded bg-leaf-soft px-1.5 py-0.5 text-[11px] font-medium text-leaf">
                        Jain
                      </span>
                    )}
                  </div>

                  <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-muted">
                    <span className="font-semibold text-ink">₹{dish.price}</span>
                    <span className="inline-flex items-center gap-0.5">
                      <Flame className="h-3 w-3" />
                      Spice {dish.spice_level}/5
                    </span>
                    <span>{dish.prep_minutes}m prep</span>
                    <span>★ {dish.rating.toFixed(1)}</span>
                    {dish.allergens.length > 0 && (
                      <span>Allergens: {dish.allergens.join(", ")}</span>
                    )}
                  </div>

                  {!dish.eligible && dish.ineligibility_reasons.length > 0 && (
                    <p className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-red-700">
                      <ShieldAlert className="h-3.5 w-3.5" />
                      {dish.ineligibility_reasons.join("; ")}
                    </p>
                  )}
                </div>

                <button
                  type="button"
                  disabled={!dish.eligible || busy}
                  onClick={() => void handleAdd(dish.id, false)}
                  className="rounded-lg bg-coral px-3.5 py-2 text-xs font-semibold text-white hover:bg-coral-hover disabled:cursor-not-allowed disabled:bg-line disabled:text-muted"
                >
                  {dish.eligible ? "Add to cart" : "Ineligible"}
                </button>
              </div>
            ))}
          </div>
        </div>

        <aside className="space-y-4 lg:col-span-4">
          {preview && user ? (
            <OrderConfirmationCard
              restaurantName={preview.restaurant_name}
              items={preview.items}
              totalAmount={preview.total_amount}
              etaMinutes={preview.estimated_eta.eta_minutes}
              deliveryAddress={preview.delivery_address}
              diet={user.diet}
              allergens={user.allergens}
              expiresAt={preview.expires_at}
              requiresHighValueConfirm={preview.requires_high_value_confirm}
              highValueStepActive={highValueStep}
              submitting={busy}
              error={orderError}
              onConfirm={() => void handleConfirmOrder()}
              onConfirmHighValue={() => void handleConfirmHighValue()}
              onEditCart={() => {
                setPreview(null);
                setHighValueStep(false);
              }}
            />
          ) : (
            <CartPanel
              cart={cart}
              busy={busy}
              onUpdateQty={(id, q) => void handleUpdateQty(id, q)}
              onRemoveItem={(id) => void handleRemoveItem(id)}
              onClearCart={() => void handleClearCart()}
              onReviewOrder={() => void handleReviewOrder()}
            />
          )}
        </aside>
      </div>
    </main>
  );
}
