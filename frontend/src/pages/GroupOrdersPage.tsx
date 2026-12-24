import {
  Check,
  Copy,
  Link2,
  Minus,
  Plus,
  ShieldAlert,
  Trash2,
  Users,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ApiError, apiClient } from "../api/client";
import { OrderConfirmationCard } from "../components/OrderConfirmationCard";
import { useAuth } from "../context/useAuth";
import type {
  GroupCheckoutPreviewResponse,
  GroupOrderDetail,
  RestaurantMenuResponse,
  RestaurantSummary,
} from "../types/api";

export function GroupOrdersPage() {
  const { user } = useAuth();
  const { groupId } = useParams<{ groupId?: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [groups, setGroups] = useState<GroupOrderDetail[]>([]);
  const [activeGroup, setActiveGroup] = useState<GroupOrderDetail | null>(null);
  const [menu, setMenu] = useState<RestaurantMenuResponse | null>(null);
  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);

  const [newName, setNewName] = useState("");
  const [selectedRestId, setSelectedRestId] = useState("");
  const [groupBudget, setGroupBudget] = useState("");
  const [joinTokenInput, setJoinTokenInput] = useState(
    () => searchParams.get("invite") ?? ""
  );
  const [latestInviteToken, setLatestInviteToken] = useState<string | null>(
    null
  );
  const [copiedInvite, setCopiedInvite] = useState(false);

  const [checkoutPreview, setCheckoutPreview] =
    useState<GroupCheckoutPreviewResponse | null>(null);
  const [personalCartConflict, setPersonalCartConflict] = useState(false);
  const [highValueStep, setHighValueStep] = useState(false);
  const [deliveryAddress, setDeliveryAddress] = useState(
    user?.delivery_address ?? ""
  );

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const streamAbortRef = useRef<AbortController | null>(null);

  const loadGroupsAndRestaurants = useCallback(async () => {
    try {
      const [grpRes, restRes] = await Promise.all([
        apiClient.listGroups(),
        apiClient.searchRestaurants({ city: user?.city, limit: 30 }),
      ]);
      setGroups(grpRes.items);
      const openRests = restRes.items.filter((r) => r.is_open);
      setRestaurants(openRests);
      if (!selectedRestId && openRests.length > 0) {
        setSelectedRestId(openRests[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load groups");
    } finally {
      setLoading(false);
    }
  }, [selectedRestId, user?.city]);

  useEffect(() => {
    void loadGroupsAndRestaurants();
  }, [loadGroupsAndRestaurants]);

  useEffect(() => {
    const inviteFromQuery = searchParams.get("invite");
    if (!inviteFromQuery) return;
    setJoinTokenInput(inviteFromQuery);
    void (async () => {
      setBusy(true);
      setError(null);
      try {
        const joined = await apiClient.joinGroup(inviteFromQuery);
        setActiveGroup(joined);
        navigate(`/groups/${joined.id}`, { replace: true });
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to join group");
      } finally {
        setBusy(false);
      }
    })();
  }, [navigate, searchParams]);

  const startGroupStream = useCallback((id: string) => {
    streamAbortRef.current?.abort();
    const controller = new AbortController();
    streamAbortRef.current = controller;

    void (async () => {
      try {
        await apiClient.streamGroupEvents(
          id,
          (ev) => {
            if (ev.event === "group_snapshot" || ev.event === "group_updated") {
              const detail = ev.data as GroupOrderDetail;
              setActiveGroup(detail);
              setGroups((prev) =>
                prev.map((g) => (g.id === detail.id ? detail : g))
              );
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
    if (!groupId) {
      streamAbortRef.current?.abort();
      setActiveGroup(null);
      setMenu(null);
      return;
    }
    let cancelled = false;
    void (async () => {
      setError(null);
      try {
        const detail = await apiClient.getGroup(groupId);
        if (cancelled) return;
        setActiveGroup(detail);
        startGroupStream(groupId);
        if (detail.restaurant?.id) {
          const m = await apiClient.getRestaurantMenu(detail.restaurant.id, {
            eligible_only: false,
          });
          if (!cancelled) setMenu(m);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load group");
        }
      }
    })();
    return () => {
      cancelled = true;
      streamAbortRef.current?.abort();
    };
  }, [groupId, startGroupStream]);

  const handleCreateGroup = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedRestId || busy) return;
    setBusy(true);
    setError(null);
    try {
      const budgetNum = groupBudget.trim() ? Number(groupBudget.trim()) : null;
      const res = await apiClient.createGroup({
        restaurant_id: selectedRestId,
        name: newName.trim() || undefined,
        group_budget: budgetNum,
      });
      setLatestInviteToken(res.invite_token);
      setNewName("");
      setGroupBudget("");
      await loadGroupsAndRestaurants();
      navigate(`/groups/${res.group.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create group");
    } finally {
      setBusy(false);
    }
  };

  const handleJoinByToken = async (e: FormEvent) => {
    e.preventDefault();
    if (!joinTokenInput.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const joined = await apiClient.joinGroup(joinTokenInput.trim());
      setJoinTokenInput("");
      await loadGroupsAndRestaurants();
      navigate(`/groups/${joined.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to join group");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateInvite = async () => {
    if (!activeGroup || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.createGroupInvite(activeGroup.id);
      setLatestInviteToken(res.invite_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create invite");
    } finally {
      setBusy(false);
    }
  };

  const handleRevokeInvites = async () => {
    if (!activeGroup || busy) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient.revokeGroupInvites(activeGroup.id);
      setLatestInviteToken(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke invites");
    } finally {
      setBusy(false);
    }
  };

  const handleCopyInviteLink = async () => {
    if (!latestInviteToken) return;
    const url = `${window.location.origin}/groups/join?invite=${encodeURIComponent(
      latestInviteToken
    )}`;
    await navigator.clipboard.writeText(url);
    setCopiedInvite(true);
    setTimeout(() => setCopiedInvite(false), 2000);
  };

  const handleAddItem = async (dishId: string) => {
    if (!activeGroup || busy) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await apiClient.addGroupItem(activeGroup.id, dishId, 1);
      setActiveGroup(updated);
      setCheckoutPreview(null);
      setHighValueStep(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add item");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateQty = async (itemId: string, quantity: number) => {
    if (!activeGroup || busy) return;
    setBusy(true);
    setError(null);
    try {
      const updated =
        quantity <= 0
          ? await apiClient.removeGroupItem(activeGroup.id, itemId)
          : await apiClient.updateGroupItem(activeGroup.id, itemId, quantity);
      setActiveGroup(updated);
      setCheckoutPreview(null);
      setHighValueStep(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update item");
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewCheckout = async (replacePersonalCart = false) => {
    if (!activeGroup || busy) return;
    setBusy(true);
    setError(null);
    setPersonalCartConflict(false);
    try {
      const res = await apiClient.previewGroupCheckout(activeGroup.id, {
        replace_personal_cart: replacePersonalCart,
        delivery_address: deliveryAddress.trim() || undefined,
      });
      setCheckoutPreview(res);
      setHighValueStep(false);
    } catch (err) {
      if (err instanceof ApiError && err.code === "PERSONAL_CART_CONFLICT") {
        setPersonalCartConflict(true);
      }
      setError(err instanceof Error ? err.message : "Failed to preview checkout");
    } finally {
      setBusy(false);
    }
  };

  const handlePlaceGroupOrder = async () => {
    if (!activeGroup || !checkoutPreview || busy) return;
    if (
      checkoutPreview.preview.requires_high_value_confirm &&
      !highValueStep
    ) {
      setHighValueStep(true);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.placeGroupCheckout(activeGroup.id, {
        expected_version: checkoutPreview.group_version,
        confirmation_id: checkoutPreview.preview.confirmation_token,
        confirm_high_value: checkoutPreview.preview.requires_high_value_confirm,
        high_value_challenge_token:
          checkoutPreview.preview.high_value_challenge_token ?? undefined,
        delivery_address: deliveryAddress.trim() || undefined,
      });
      setCheckoutPreview(null);
      setHighValueStep(false);
      navigate(`/orders/${res.order.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to place group order");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink">Group Ordering</h1>
          <p className="mt-0.5 text-sm text-muted">
            Share a live cart with friends. Every dish is checked against both
            your restrictions and the host&apos;s checkout rules.
          </p>
        </div>
        <Link
          to="/app"
          className="rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-medium text-ink hover:bg-cream"
        >
          Back to Genie Chat
        </Link>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          {error}
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-[320px_1fr]">
        {/* Left column: Create, Join & My Groups */}
        <div className="space-y-4">
          <form
            onSubmit={handleCreateGroup}
            className="rounded-2xl border border-line bg-surface p-4"
          >
            <h2 className="text-sm font-semibold text-ink">
              Start a group order
            </h2>
            <div className="mt-3 space-y-2.5 text-sm">
              <label className="block">
                <span className="text-xs font-medium text-muted">
                  Restaurant ({user?.city})
                </span>
                <select
                  value={selectedRestId}
                  onChange={(e) => setSelectedRestId(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-line bg-cream px-3 py-2 text-sm text-ink"
                >
                  {restaurants.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name} ({r.cuisine})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted">
                  Group name (optional)
                </span>
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="Team Lunch"
                  className="mt-1 w-full rounded-lg border border-line bg-cream px-3 py-2 text-sm text-ink"
                />
              </label>
              <label className="block">
                <span className="text-xs font-medium text-muted">
                  Group budget ₹ (optional)
                </span>
                <input
                  type="number"
                  min={1}
                  value={groupBudget}
                  onChange={(e) => setGroupBudget(e.target.value)}
                  placeholder="1500"
                  className="mt-1 w-full rounded-lg border border-line bg-cream px-3 py-2 text-sm text-ink"
                />
              </label>
              <button
                type="submit"
                disabled={busy || !selectedRestId}
                className="w-full rounded-lg bg-coral px-3 py-2 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
              >
                Create group
              </button>
            </div>
          </form>

          <form
            onSubmit={handleJoinByToken}
            className="rounded-2xl border border-line bg-surface p-4"
          >
            <h2 className="text-sm font-semibold text-ink">
              Join with invite token
            </h2>
            <div className="mt-2.5 flex gap-2">
              <input
                type="text"
                value={joinTokenInput}
                onChange={(e) => setJoinTokenInput(e.target.value)}
                placeholder="Paste invite token"
                className="min-w-0 flex-1 rounded-lg border border-line bg-cream px-3 py-2 text-sm text-ink"
              />
              <button
                type="submit"
                disabled={busy || !joinTokenInput.trim()}
                className="rounded-lg border border-line bg-surface px-3 py-2 text-sm font-medium text-ink hover:bg-cream disabled:opacity-50"
              >
                Join
              </button>
            </div>
          </form>

          <div className="rounded-2xl border border-line bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink">Your groups</h2>
            {loading ? (
              <p className="mt-2 text-xs text-muted">Loading…</p>
            ) : groups.length === 0 ? (
              <p className="mt-2 text-xs text-muted">No group orders yet.</p>
            ) : (
              <ul className="mt-2 space-y-2">
                {groups.map((g) => (
                  <li key={g.id}>
                    <Link
                      to={`/groups/${g.id}`}
                      className={`block rounded-xl border px-3 py-2 text-sm ${
                        activeGroup?.id === g.id
                          ? "border-coral bg-coral-soft/60"
                          : "border-line bg-cream/50 hover:bg-cream"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-ink">{g.name}</span>
                        <span className="rounded-full bg-surface px-2 py-0.5 text-[10px] font-semibold text-muted">
                          {g.status}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-muted">
                        {g.restaurant?.name} · ₹{g.subtotal} · {g.members.length}{" "}
                        member(s)
                      </p>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* Right column: Active group workspace */}
        {activeGroup ? (
          <div className="space-y-5">
            <div className="rounded-2xl border border-line bg-surface p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-xl font-bold text-ink">
                      {activeGroup.name}
                    </h2>
                    <span className="rounded-full bg-coral-soft px-2.5 py-0.5 text-xs font-semibold text-coral">
                      {activeGroup.status}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-muted">
                    {activeGroup.restaurant?.name} ({activeGroup.restaurant?.cuisine})
                    {" · "}v{activeGroup.version}
                  </p>
                </div>

                {activeGroup.is_host && (
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => void handleGenerateInvite()}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-cream"
                    >
                      <Link2 className="h-3.5 w-3.5" />
                      New invite link
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleRevokeInvites()}
                      disabled={busy}
                      className="rounded-lg border border-line bg-surface px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                    >
                      Revoke invites
                    </button>
                  </div>
                )}
              </div>

              <p className="mt-3 rounded-lg bg-leaf-soft/60 px-3 py-2 text-xs text-leaf">
                {activeGroup.compatibility_note}
              </p>

              {latestInviteToken && activeGroup.is_host && (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-cream p-3 text-xs">
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-ink">
                      Shareable invite link (token does not expose your session):
                    </p>
                    <code className="mt-0.5 block truncate text-[11px] text-muted">
                      {`${window.location.origin}/groups/join?invite=${latestInviteToken}`}
                    </code>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleCopyInviteLink()}
                    className="inline-flex items-center gap-1 rounded-lg bg-coral px-3 py-1.5 font-medium text-white hover:bg-coral-hover"
                  >
                    {copiedInvite ? (
                      <>
                        <Check className="h-3.5 w-3.5" />
                        Copied
                      </>
                    ) : (
                      <>
                        <Copy className="h-3.5 w-3.5" />
                        Copy link
                      </>
                    )}
                  </button>
                </div>
              )}

              {/* Members & informational contributions */}
              <div className="mt-4">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted">
                  <Users className="h-3.5 w-3.5" />
                  Members ({activeGroup.members.length})
                </h3>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {activeGroup.members.map((m) => (
                    <div
                      key={m.id}
                      className="flex items-center justify-between rounded-xl border border-line bg-cream/50 px-3 py-2 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-ink">
                          {m.display_name}{" "}
                          {m.role === "host" && (
                            <span className="text-coral">(Host)</span>
                          )}
                        </p>
                        <p className="text-[11px] text-muted">
                          {m.diet}
                          {m.allergens.length > 0
                            ? ` · no ${m.allergens.join(", ")}`
                            : ""}
                        </p>
                      </div>
                      <span className="font-semibold text-ink">
                        ₹{m.contribution_amount}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Shared cart & host checkout */}
            <div className="grid gap-5 lg:grid-cols-2">
              <div className="rounded-2xl border border-line bg-surface p-4">
                <h3 className="text-sm font-semibold text-ink">Shared cart</h3>
                {activeGroup.items.length === 0 ? (
                  <p className="mt-2 text-xs text-muted">
                    No items yet. Pick dishes from the menu below.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2">
                    {activeGroup.items.map((item) => (
                      <li
                        key={item.id}
                        className="flex items-center justify-between gap-2 rounded-xl border border-line bg-cream/40 px-3 py-2 text-xs"
                      >
                        <div>
                          <p className="font-medium text-ink">
                            {item.dish_name}
                          </p>
                          <p className="text-[11px] text-muted">
                            Added by {item.member_name} · ₹{item.unit_price} each
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          {item.is_mine &&
                          (activeGroup.status === "OPEN" ||
                            activeGroup.status === "CHECKOUT_PENDING") ? (
                            <>
                              <button
                                type="button"
                                aria-label={`Decrease ${item.dish_name}`}
                                onClick={() =>
                                  void handleUpdateQty(
                                    item.id,
                                    item.quantity - 1
                                  )
                                }
                                className="rounded border border-line bg-surface p-1 hover:bg-cream"
                              >
                                <Minus className="h-3 w-3" />
                              </button>
                              <span className="w-4 text-center font-semibold">
                                {item.quantity}
                              </span>
                              <button
                                type="button"
                                aria-label={`Increase ${item.dish_name}`}
                                onClick={() =>
                                  void handleUpdateQty(
                                    item.id,
                                    item.quantity + 1
                                  )
                                }
                                className="rounded border border-line bg-surface p-1 hover:bg-cream"
                              >
                                <Plus className="h-3 w-3" />
                              </button>
                              <button
                                type="button"
                                aria-label={`Remove ${item.dish_name}`}
                                onClick={() => void handleUpdateQty(item.id, 0)}
                                className="rounded p-1 text-red-600 hover:bg-red-50"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </>
                          ) : (
                            <span className="font-medium text-ink">
                              ×{item.quantity} · ₹{item.line_total}
                            </span>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}

                <div className="mt-4 border-t border-line pt-3 text-sm">
                  <div className="flex items-center justify-between font-bold text-ink">
                    <span>Shared subtotal</span>
                    <span>₹{activeGroup.subtotal}</span>
                  </div>
                  {activeGroup.budget_exceeded && (
                    <p className="mt-1.5 text-xs text-amber-800">
                      Exceeds group budget of ₹{activeGroup.group_budget}.
                    </p>
                  )}
                </div>

                {activeGroup.is_host &&
                  (activeGroup.status === "OPEN" ||
                    activeGroup.status === "CHECKOUT_PENDING") && (
                    <div className="mt-4 space-y-2.5">
                      <label className="block text-xs">
                        <span className="font-medium text-muted">
                          Delivery address
                        </span>
                        <input
                          type="text"
                          value={deliveryAddress}
                          onChange={(e) => setDeliveryAddress(e.target.value)}
                          placeholder="Host delivery address"
                          className="mt-1 w-full rounded-lg border border-line bg-cream px-3 py-1.5 text-xs text-ink"
                        />
                      </label>

                      {personalCartConflict && (
                        <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
                          <div className="flex items-start gap-2">
                            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                            <div>
                              <p className="font-semibold">
                                Personal cart is non-empty
                              </p>
                              <p className="mt-0.5">
                                Replace your personal cart with this group order
                                to preview checkout?
                              </p>
                              <button
                                type="button"
                                onClick={() => void handlePreviewCheckout(true)}
                                className="mt-2 rounded-lg bg-coral px-3 py-1 font-medium text-white hover:bg-coral-hover"
                              >
                                Replace personal cart & preview
                              </button>
                            </div>
                          </div>
                        </div>
                      )}

                      {!checkoutPreview ? (
                        <button
                          type="button"
                          disabled={busy || activeGroup.items.length === 0}
                          onClick={() => void handlePreviewCheckout(false)}
                          className="w-full rounded-lg bg-coral px-3 py-2 text-sm font-semibold text-white hover:bg-coral-hover disabled:opacity-50"
                        >
                          Preview group checkout
                        </button>
                      ) : (
                        <OrderConfirmationCard
                          restaurantName={
                            activeGroup.restaurant?.name ?? "Group Restaurant"
                          }
                          items={checkoutPreview.preview.items}
                          totalAmount={checkoutPreview.preview.total_amount}
                          etaMinutes={
                            checkoutPreview.preview.estimated_eta.eta_minutes
                          }
                          deliveryAddress={
                            checkoutPreview.preview.delivery_address
                          }
                          diet={user?.diet ?? "veg"}
                          allergens={user?.allergens ?? []}
                          expiresAt={checkoutPreview.preview.expires_at}
                          requiresHighValueConfirm={
                            checkoutPreview.preview.requires_high_value_confirm
                          }
                          highValueStepActive={highValueStep}
                          submitting={busy}
                          error={error}
                          onConfirm={() => void handlePlaceGroupOrder()}
                          onConfirmHighValue={() => void handlePlaceGroupOrder()}
                          onEditCart={() => {
                            setCheckoutPreview(null);
                            setHighValueStep(false);
                          }}
                        />
                      )}
                    </div>
                  )}

                {activeGroup.order_id && (
                  <Link
                    to={`/orders/${activeGroup.order_id}`}
                    className="mt-4 inline-block rounded-lg bg-leaf px-3 py-2 text-xs font-semibold text-white"
                  >
                    Track placed group order →
                  </Link>
                )}
              </div>

              {/* Group menu */}
              <div className="rounded-2xl border border-line bg-surface p-4">
                <h3 className="text-sm font-semibold text-ink">
                  Restaurant menu
                </h3>
                {!menu ? (
                  <p className="mt-2 text-xs text-muted">Loading menu…</p>
                ) : (
                  <ul className="mt-3 max-h-[460px] space-y-2 overflow-y-auto pr-1">
                    {menu.dishes.map((dish) => (
                      <li
                        key={dish.id}
                        className="flex items-center justify-between gap-2 rounded-xl border border-line bg-cream/40 px-3 py-2 text-xs"
                      >
                        <div>
                          <p className="font-medium text-ink">{dish.name}</p>
                          <p className="text-[11px] text-muted">
                            ₹{dish.price} · {dish.veg_type} · Spice{" "}
                            {dish.spice_level}/5
                            {dish.allergens.length > 0
                              ? ` · Contains ${dish.allergens.join(", ")}`
                              : ""}
                          </p>
                          {!dish.eligible && dish.ineligibility_reasons.length > 0 && (
                            <p className="text-[11px] text-red-700">
                              {dish.ineligibility_reasons.join("; ")}
                            </p>
                          )}
                        </div>
                        <button
                          type="button"
                          disabled={
                            busy ||
                            !dish.eligible ||
                            (activeGroup.status !== "OPEN" &&
                              activeGroup.status !== "CHECKOUT_PENDING")
                          }
                          onClick={() => void handleAddItem(dish.id)}
                          className="shrink-0 rounded-lg bg-coral px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-coral-hover disabled:opacity-40"
                        >
                          Add
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-center rounded-2xl border border-line bg-surface p-8 text-center text-sm text-muted">
            Select a group order, create a new one, or paste an invite token to
            collaborate in real time.
          </div>
        )}
      </div>
    </main>
  );
}
