import { consumeSSEStream, type ParsedSSEEvent } from "./sse";
import type {
  AuthResponse,
  CartResponse,
  ChatActionType,
  ConfirmHighValueResponse,
  ConversationDetailResponse,
  ConversationSummary,
  ContextualRecommendationsResponse,
  DietType,
  GroupCheckoutPlaceResponse,
  GroupCheckoutPreviewResponse,
  GroupCreateResponse,
  GroupOrderDetail,
  LanguageType,
  OrderResponse,
  PreviewOrderResponse,
  RestaurantMenuResponse,
  RestaurantSearchResponse,
  UserProfile,
  VoiceTranscribeResponse,
} from "../types/api";

const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "").trim().replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code = "API_ERROR",
    details?: Record<string, unknown>
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let unauthorizedHandler: (() => void) | null = null;
let tokenGetter: () => string | null = () => null;

export function configureApiAuth(
  getToken: () => string | null,
  onUnauthorized: () => void
): void {
  tokenGetter = getToken;
  unauthorizedHandler = onUnauthorized;
}

export function getApiBaseUrl(): string {
  return API_BASE || window.location.origin;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  { skipAuthRedirect = false }: { skipAuthRedirect?: boolean } = {}
): Promise<T> {
  const headers = new Headers(options.headers);
  if (
    options.body !== undefined &&
    !(options.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  const token = tokenGetter();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401 && !skipAuthRedirect) {
    unauthorizedHandler?.();
  }

  if (!response.ok) {
    let code = `HTTP_${response.status}`;
    let message = `Request failed (${response.status})`;
    let details: Record<string, unknown> | undefined;
    try {
      const payload = (await response.json()) as {
        error?: { code?: string; message?: string; details?: Record<string, unknown> };
      };
      if (payload?.error) {
        code = payload.error.code ?? code;
        message = payload.error.message ?? message;
        details = payload.error.details;
      }
    } catch {
      // Ignore JSON parse failure on non-JSON error bodies
    }
    throw new ApiError(message, response.status, code, details);
  }

  return (await response.json()) as T;
}

export const apiClient = {
  register(body: {
    name: string;
    email: string;
    password: string;
    city: string;
    diet: DietType;
    allergens: string[];
    default_budget: number | null;
    delivery_address: string | null;
  }): Promise<AuthResponse> {
    return request<AuthResponse>(
      "/api/auth/register",
      { method: "POST", body: JSON.stringify(body) },
      { skipAuthRedirect: true }
    );
  },

  login(body: { email: string; password: string }): Promise<AuthResponse> {
    return request<AuthResponse>(
      "/api/auth/login",
      { method: "POST", body: JSON.stringify(body) },
      { skipAuthRedirect: true }
    );
  },

  getProfile(): Promise<UserProfile> {
    return request<UserProfile>("/api/profile");
  },

  updateProfile(body: {
    name?: string;
    delivery_address?: string | null;
    city?: string;
    diet?: DietType;
    allergens?: string[];
    default_budget?: number | null;
    preferred_language?: LanguageType;
  }): Promise<UserProfile> {
    return request<UserProfile>("/api/profile", {
      method: "PATCH",
      body: JSON.stringify(body),
    });
  },

  searchRestaurants(params: {
    city?: string;
    query?: string;
    cuisine?: string;
    diet?: DietType;
    min_rating?: number;
    max_price?: number;
    max_spice?: number;
    max_eta?: number;
    limit?: number;
    offset?: number;
  }): Promise<RestaurantSearchResponse> {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") {
        qs.set(k, String(v));
      }
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<RestaurantSearchResponse>(`/api/restaurants${suffix}`);
  },

  getRestaurantMenu(
    restaurantId: string,
    params: {
      query?: string;
      max_price?: number;
      max_spice?: number;
      eligible_only?: boolean;
    } = {}
  ): Promise<RestaurantMenuResponse> {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") {
        qs.set(k, String(v));
      }
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<RestaurantMenuResponse>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu${suffix}`
    );
  },

  getCart(): Promise<CartResponse> {
    return request<CartResponse>("/api/cart");
  },

  addToCart(body: {
    dish_id: string;
    quantity: number;
    replace_cart?: boolean;
  }): Promise<CartResponse> {
    return request<CartResponse>("/api/cart/items", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  updateCartItem(itemId: string, quantity: number): Promise<CartResponse> {
    return request<CartResponse>(`/api/cart/items/${encodeURIComponent(itemId)}`, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    });
  },

  removeCartItem(itemId: string): Promise<CartResponse> {
    return request<CartResponse>(`/api/cart/items/${encodeURIComponent(itemId)}`, {
      method: "DELETE",
    });
  },

  clearCart(): Promise<CartResponse> {
    return request<CartResponse>("/api/cart", { method: "DELETE" });
  },

  previewOrder(body: {
    delivery_address?: string;
    max_budget?: number;
  } = {}): Promise<PreviewOrderResponse> {
    return request<PreviewOrderResponse>("/api/orders/preview", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  confirmHighValueOrder(body: {
    confirmation_token: string;
    challenge_token: string;
  }): Promise<ConfirmHighValueResponse> {
    return request<ConfirmHighValueResponse>("/api/orders/confirm-high-value", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  placeOrder(body: {
    confirmation_token: string;
    confirm_high_value?: boolean;
    high_value_challenge_token?: string | null;
  }): Promise<OrderResponse> {
    return request<OrderResponse>("/api/orders", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  listOrders(): Promise<{ items: OrderResponse[] }> {
    return request<{ items: OrderResponse[] }>("/api/orders");
  },

  getOrder(orderId: string): Promise<OrderResponse> {
    return request<OrderResponse>(`/api/orders/${encodeURIComponent(orderId)}`);
  },

  cancelOrder(orderId: string, reason?: string): Promise<OrderResponse> {
    return request<OrderResponse>(
      `/api/orders/${encodeURIComponent(orderId)}/cancel`,
      {
        method: "POST",
        body: JSON.stringify(reason ? { reason } : {}),
      }
    );
  },

  async streamOrderEvents(
    orderId: string,
    onEvent: (ev: ParsedSSEEvent) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const headers = new Headers();
    const token = tokenGetter();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    const response = await fetch(
      `${API_BASE}/api/orders/${encodeURIComponent(orderId)}/events`,
      { method: "GET", headers, signal }
    );
    if (response.status === 401) {
      unauthorizedHandler?.();
      throw new ApiError("Session expired", 401, "INVALID_TOKEN");
    }
    if (!response.ok || !response.body) {
      throw new ApiError(
        `Failed to stream order events (${response.status})`,
        response.status
      );
    }
    await consumeSSEStream(response.body, onEvent, signal);
  },

  createConversation(title = "New Order"): Promise<ConversationSummary> {
    return request<ConversationSummary>("/api/chat/conversations", {
      method: "POST",
      body: JSON.stringify({ title }),
    });
  },

  listConversations(): Promise<{ items: ConversationSummary[] }> {
    return request<{ items: ConversationSummary[] }>("/api/chat/conversations");
  },

  getConversation(conversationId: string): Promise<ConversationDetailResponse> {
    return request<ConversationDetailResponse>(
      `/api/chat/conversations/${encodeURIComponent(conversationId)}`
    );
  },

  async streamChatMessage(
    conversationId: string,
    body: { message: string; action?: ChatActionType | null },
    onEvent: (ev: ParsedSSEEvent) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const headers = new Headers({ "Content-Type": "application/json" });
    const token = tokenGetter();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    const response = await fetch(
      `${API_BASE}/api/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
      {
        method: "POST",
        headers,
        body: JSON.stringify({ ...body, stream: true }),
        signal,
      }
    );
    if (response.status === 401) {
      unauthorizedHandler?.();
      throw new ApiError("Session expired", 401, "INVALID_TOKEN");
    }
    if (!response.ok || !response.body) {
      throw new ApiError(
        `Chat request failed (${response.status})`,
        response.status
      );
    }
    await consumeSSEStream(response.body, onEvent, signal);
  },

  async transcribeVoice(
    file: Blob,
    language?: string,
    durationSeconds?: number
  ): Promise<VoiceTranscribeResponse> {
    const formData = new FormData();
    formData.append("file", file, "recording.webm");
    if (language) {
      formData.append("language", language);
    }
    if (durationSeconds !== undefined) {
      formData.append("duration_seconds", String(durationSeconds));
    }
    const headers = new Headers();
    const token = tokenGetter();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    const response = await fetch(`${API_BASE}/api/voice/transcribe`, {
      method: "POST",
      headers,
      body: formData,
    });
    if (response.status === 401) {
      unauthorizedHandler?.();
      throw new ApiError("Session expired", 401, "INVALID_TOKEN");
    }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const errObj = data?.error || data;
      throw new ApiError(
        errObj?.message || `Voice transcription failed (${response.status})`,
        response.status,
        errObj?.code
      );
    }
    return data as VoiceTranscribeResponse;
  },

  getContextualRecommendations(
    limit = 4
  ): Promise<ContextualRecommendationsResponse> {
    return request<ContextualRecommendationsResponse>(
      `/api/context/recommendations?limit=${limit}`
    );
  },

  listGroups(): Promise<{ items: GroupOrderDetail[] }> {
    return request<{ items: GroupOrderDetail[] }>("/api/groups");
  },

  createGroup(payload: {
    restaurant_id: string;
    name?: string;
    group_budget?: number | null;
  }): Promise<GroupCreateResponse> {
    return request<GroupCreateResponse>("/api/groups", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  joinGroup(inviteToken: string): Promise<GroupOrderDetail> {
    return request<GroupOrderDetail>("/api/groups/join", {
      method: "POST",
      body: JSON.stringify({ invite_token: inviteToken }),
    });
  },

  getGroup(groupId: string): Promise<GroupOrderDetail> {
    return request<GroupOrderDetail>(
      `/api/groups/${encodeURIComponent(groupId)}`
    );
  },

  createGroupInvite(
    groupId: string
  ): Promise<{ invite_token: string; expires_at: string }> {
    return request<{ invite_token: string; expires_at: string }>(
      `/api/groups/${encodeURIComponent(groupId)}/invites`,
      { method: "POST" }
    );
  },

  revokeGroupInvites(groupId: string): Promise<{ revoked_count: number }> {
    return request<{ revoked_count: number }>(
      `/api/groups/${encodeURIComponent(groupId)}/invites/revoke`,
      { method: "POST" }
    );
  },

  closeGroup(groupId: string): Promise<GroupOrderDetail> {
    return request<GroupOrderDetail>(
      `/api/groups/${encodeURIComponent(groupId)}/close`,
      { method: "POST" }
    );
  },

  addGroupItem(
    groupId: string,
    dishId: string,
    quantity = 1
  ): Promise<GroupOrderDetail> {
    return request<GroupOrderDetail>(
      `/api/groups/${encodeURIComponent(groupId)}/items`,
      {
        method: "POST",
        body: JSON.stringify({ dish_id: dishId, quantity }),
      }
    );
  },

  updateGroupItem(
    groupId: string,
    itemId: string,
    quantity: number
  ): Promise<GroupOrderDetail> {
    return request<GroupOrderDetail>(
      `/api/groups/${encodeURIComponent(groupId)}/items/${encodeURIComponent(itemId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ quantity }),
      }
    );
  },

  removeGroupItem(groupId: string, itemId: string): Promise<GroupOrderDetail> {
    return request<GroupOrderDetail>(
      `/api/groups/${encodeURIComponent(groupId)}/items/${encodeURIComponent(itemId)}`,
      { method: "DELETE" }
    );
  },

  previewGroupCheckout(
    groupId: string,
    payload: {
      replace_personal_cart?: boolean;
      delivery_address?: string;
      max_budget?: number;
    }
  ): Promise<GroupCheckoutPreviewResponse> {
    return request<GroupCheckoutPreviewResponse>(
      `/api/groups/${encodeURIComponent(groupId)}/checkout/preview`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  placeGroupCheckout(
    groupId: string,
    payload: {
      expected_version: number;
      confirmation_id: string;
      confirm_high_value?: boolean;
      high_value_challenge_token?: string | null;
      delivery_address?: string;
    }
  ): Promise<GroupCheckoutPlaceResponse> {
    return request<GroupCheckoutPlaceResponse>(
      `/api/groups/${encodeURIComponent(groupId)}/checkout/place`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async streamGroupEvents(
    groupId: string,
    onEvent: (ev: ParsedSSEEvent) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const headers = new Headers();
    const token = tokenGetter();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    const response = await fetch(
      `${API_BASE}/api/groups/${encodeURIComponent(groupId)}/events`,
      {
        method: "GET",
        headers,
        signal,
      }
    );
    if (response.status === 401) {
      unauthorizedHandler?.();
      throw new ApiError("Session expired", 401, "INVALID_TOKEN");
    }
    if (!response.ok || !response.body) {
      throw new ApiError(
        `Group event stream failed (${response.status})`,
        response.status
      );
    }
    await consumeSSEStream(response.body, onEvent, signal);
  },
};
