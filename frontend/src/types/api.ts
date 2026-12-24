export type DietType = "veg" | "nonveg" | "jain" | "eggetarian";
export type LanguageType = "en" | "hinglish" | "hi";

export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export type ConversationStage =
  | "BROWSING"
  | "CART_EDITING"
  | "AWAITING_CLARIFICATION"
  | "AWAITING_ORDER_CONFIRMATION"
  | "AWAITING_HIGH_VALUE_CONFIRMATION"
  | "ORDER_PLACED";

export type ChatActionType =
  | "confirm_order"
  | "confirm_high_value"
  | "cancel_confirmation"
  | "approve_replace_cart";

export interface UserProfile {
  id: string;
  name: string;
  email: string;
  is_eval: boolean;
  diet: DietType;
  allergens: string[];
  city: string;
  default_budget: number | null;
  preferred_language?: LanguageType;
  delivery_address: string | null;
  lat: number | null;
  lng: number | null;
  created_at: string;
  updated_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface ETAInfo {
  eta_minutes: number;
  prep_minutes: number;
  travel_minutes: number;
  distance_km: number;
  coordinate_source: string;
  methodology: string;
}

export interface RestaurantSummary {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  untrusted_description: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  estimated_eta: ETAInfo;
}

export interface RestaurantSearchResponse {
  total: number;
  limit: number;
  offset: number;
  items: RestaurantSummary[];
}

export interface DishMenuItem {
  id: string;
  restaurant_id: string;
  name: string;
  price: number;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  allergens: string[];
  spice_level: number;
  prep_minutes: number;
  rating: number;
  eligible: boolean;
  ineligibility_reasons: string[];
}

export interface RestaurantMenuResponse {
  restaurant: RestaurantSummary;
  total_dishes: number;
  dishes: DishMenuItem[];
}

export interface CartItem {
  id: string;
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  allergens: string[];
  prep_minutes: number;
}

export interface BudgetStatus {
  default_budget: number | null;
  is_over_budget: boolean;
  remaining_budget: number | null;
  warning: string | null;
}

export interface CartResponse {
  cart_id: string | null;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  budget_status: BudgetStatus;
}

export interface PreviewOrderResponse {
  confirmation_token: string;
  restaurant_id: string;
  restaurant_name: string;
  delivery_address: string;
  items: CartItem[];
  total_amount: number;
  estimated_eta: ETAInfo;
  requires_high_value_confirm: boolean;
  high_value_confirmed: boolean;
  high_value_challenge_token: string | null;
  high_value_threshold: number;
  explicit_max_budget: number | null;
  budget_status: BudgetStatus;
  expires_at: string;
}

export interface ConfirmHighValueResponse {
  confirmation_token: string;
  high_value_confirmed: boolean;
  total_amount: number;
  expires_at: string;
}

export interface OrderItemSnapshot {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface OrderStatusEvent {
  status: OrderStatus;
  note: string | null;
  created_at: string;
}

export interface OrderResponse {
  id: string;
  order_code: string;
  restaurant_id: string;
  restaurant_name: string;
  status: OrderStatus;
  total_amount: number;
  delivery_address: string;
  eta_minutes: number;
  created_at: string;
  updated_at: string;
  items: OrderItemSnapshot[];
  status_events: OrderStatusEvent[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  stage: ConversationStage;
  created_at: string;
  updated_at: string;
}

export interface ToolTraceEntry {
  tool: string;
  ok: boolean;
  error_code?: string;
  arguments?: Record<string, unknown>;
  output?: unknown;
  error?: { code: string; message: string };
  duration_ms?: number;
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant" | "tool";
  content: string;
  tool_calls: ToolTraceEntry[] | null;
  turn_metrics: Record<string, unknown> | null;
  created_at: string;
}

export interface PendingConfirmationSummary {
  confirmation_id: string;
  total_amount: number;
  requires_high_value_confirm: boolean;
  high_value_challenge_token?: string | null;
  delivery_address: string;
  eta_minutes: number;
  expires_at: string;
}

export interface ConversationDetailResponse {
  id: string;
  title: string;
  stage: ConversationStage;
  pending_confirmation: PendingConfirmationSummary | null;
  explicit_constraints: Record<string, unknown>;
  messages: ConversationMessage[];
  created_at: string;
  updated_at: string;
}

/**
 * Clean extension points prepared for Phase 7 bonus features
 * (voice input, spoken responses, Hinglish, group ordering, context-aware recommendations).
 */
export interface BonusExtensionRegistry {
  voiceInputEnabled: boolean;
  spokenResponsesEnabled: boolean;
  hinglishExamplesEnabled: boolean;
  groupOrderingEnabled: boolean;
  contextRecommendationsEnabled: boolean;
}

export interface VoiceTranscribeResponse {
  text: string;
  language: string | null;
  duration_seconds: number | null;
  model: string;
}

export interface ContextWeatherInfo {
  source: "live" | "cached" | "unavailable";
  city: string;
  temperature_c: number | null;
  weather_code?: number | null;
  condition: string | null;
  label: string | null;
}

export interface ContextualRecommendationItem {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
  price: number;
  spice_level: number;
  eta_minutes: number;
  reasons: string[];
}

export interface ContextualRecommendationsResponse {
  city: string;
  time_context: {
    period: string;
    label: string;
    local_time_iso: string;
  };
  weather: ContextWeatherInfo;
  recommendations: ContextualRecommendationItem[];
}

export type GroupOrderStatus =
  | "OPEN"
  | "CHECKOUT_PENDING"
  | "ORDERED"
  | "CLOSED"
  | "EXPIRED";

export interface GroupOrderMemberInfo {
  id: string;
  display_name: string;
  role: "host" | "participant";
  diet: DietType;
  allergens: string[];
  contribution_amount: number;
  is_me: boolean;
}

export interface GroupOrderItemInfo {
  id: string;
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  member_id: string;
  member_name: string;
  is_mine: boolean;
}

export interface GroupOrderDetail {
  id: string;
  name: string;
  status: GroupOrderStatus;
  version: number;
  is_host: boolean;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    is_open: boolean;
  } | null;
  group_budget: number | null;
  subtotal: number;
  budget_exceeded: boolean;
  order_id: string | null;
  expires_at: string;
  compatibility_note: string;
  active_invite_count: number;
  members: GroupOrderMemberInfo[];
  items: GroupOrderItemInfo[];
}

export interface GroupCreateResponse {
  group: GroupOrderDetail;
  invite_token: string;
}

export interface GroupCheckoutPreviewResponse {
  group_id: string;
  group_version: number;
  preview: PreviewOrderResponse;
}

export interface GroupCheckoutPlaceResponse {
  group_id: string;
  group_status: GroupOrderStatus;
  order: OrderResponse;
}
