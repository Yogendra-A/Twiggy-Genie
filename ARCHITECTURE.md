# ARCHITECTURE.md — Twiggy Genie

**Status:** Phase 0 — Approved

---

## 1. High-Level Architecture (Modular Monolith)

```
┌───────────────────────────┐      ┌──────────────────────────────┐
│   React + Vite Frontend   │      │    External MCP Clients      │
│ (Chat, Voice, Cart, SSE)  │      │ (Claude, Cursor, Eval Harness│
└─────────────┬─────────────┘      └──────────────┬───────────────┘
              │ HTTPS / SSE / JWT                 │ Streamable HTTP (/mcp) + JWT
              ▼                                   ▼
┌─────────────────────────────────────────────────────────────────┐
│                    FastAPI Application                          │
│  ┌──────────────┐   ┌──────────────────┐   ┌─────────────────┐ │
│  │  REST Router │   │ LangGraph Agent  │   │   MCP Server    │ │
│  │  (/api/*)    │   │ (Gemini / Groq)  │   │    (/mcp)       │ │
│  └──────┬───────┘   └────────┬─────────┘   └────────┬────────┘ │
│         │                    │                      │          │
│         └────────────────────┼──────────────────────┘          │
│                              ▼                                  │
│         ┌─────────────────────────────────────────┐            │
│         │      Shared Commerce Service Layer      │            │
│         │  (Auth, Catalog, Cart, Guardrails,      │            │
│         │   Confirmation, Orders, ETA, Group,     │            │
│         │   Context, Preferences)                 │            │
│         └────────────────────┬────────────────────┘            │
└──────────────────────────────┼──────────────────────────────────┘
                               │ SQLAlchemy 2.x (Async)
                               ▼
                   ┌───────────────────────┐
                   │   PostgreSQL (Neon)   │
                   └───────────────────────┘
```

### Key Invariants
1. **Single Source of Truth:** REST routes, MCP tools, and LangGraph tool nodes all call the exact same `CommerceService` / `GuardrailService` methods.
2. **Zero Direct LLM DB Access:** The LLM only invokes typed service-backed tools; it never generates SQL or mutates ORM models directly.
3. **Strict User Isolation:** Every service call requires an authenticated `user_id` derived from the verified JWT. Queries filter by `user_id` at the repository/service boundary.
4. **Untrusted Data Isolation:** `restaurant.description` and `dish.name` are treated as untrusted strings—delimited in LLM prompts and never trusted for state transitions, address changes, or confirmation bypasses.

---

## 2. Normalized PostgreSQL Schema

### Core Tables

1. **`users`**
   - `id` (`UUID`, PK)
   - `name` (`VARCHAR(120)`, NOT NULL)
   - `email` (`VARCHAR(255)`, UNIQUE, NOT NULL)
   - `password_hash` (`VARCHAR(255)`, NOT NULL — Argon2id)
   - `is_eval` (`BOOLEAN`, NOT NULL, DEFAULT `false`)
   - `diet` (`VARCHAR(16)`, NOT NULL, CHECK IN `('veg', 'nonveg', 'jain', 'eggetarian')`)
   - `allergens` (`JSONB`, NOT NULL, DEFAULT `'[]'`)
   - `city` (`VARCHAR(64)`, NOT NULL)
   - `default_budget` (`INTEGER`, NULLABLE, CHECK `default_budget IS NULL OR default_budget > 0`)
   - `delivery_address` (`TEXT`, NULLABLE)
   - `lat` (`DOUBLE PRECISION`, NULLABLE)
   - `lng` (`DOUBLE PRECISION`, NULLABLE)
   - `created_at` (`TIMESTAMPTZ`, NOT NULL)
   - `updated_at` (`TIMESTAMPTZ`, NOT NULL)

2. **`restaurants`** *(seeded with exact IDs `R001`–`R120`)*
   - `id` (`VARCHAR(16)`, PK)
   - `name` (`VARCHAR(120)`, NOT NULL)
   - `city` (`VARCHAR(64)`, NOT NULL, INDEX)
   - `cuisine` (`VARCHAR(64)`, NOT NULL, INDEX)
   - `description` (`TEXT`, NOT NULL)
   - `lat` (`DOUBLE PRECISION`, NOT NULL)
   - `lng` (`DOUBLE PRECISION`, NOT NULL)
   - `rating` (`NUMERIC(2,1)`, NOT NULL)
   - `open_hours` (`VARCHAR(32)`, NOT NULL)
   - `is_open` (`BOOLEAN`, NOT NULL, INDEX)
   - `price_band` (`SMALLINT`, NOT NULL, CHECK `1 <= price_band <= 4`)

3. **`dishes`** *(seeded with exact IDs `D0001`–`D3000`)*
   - `id` (`VARCHAR(16)`, PK)
   - `restaurant_id` (`VARCHAR(16)`, FK → `restaurants.id` ON DELETE CASCADE, INDEX)
   - `name` (`VARCHAR(160)`, NOT NULL)
   - `veg_type` (`VARCHAR(16)`, NOT NULL, CHECK IN `('veg', 'egg', 'nonveg')`, INDEX)
   - `jain_friendly` (`BOOLEAN`, NOT NULL, INDEX)
   - `spice_level` (`SMALLINT`, NOT NULL, CHECK `0 <= spice_level <= 5`)
   - `allergens` (`JSONB`, NOT NULL, DEFAULT `'[]'`, GIN INDEX)
   - `price` (`INTEGER`, NOT NULL, CHECK `price > 0`)
   - `prep_minutes` (`SMALLINT`, NOT NULL)
   - `rating` (`NUMERIC(2,1)`, NOT NULL)

4. **`carts`**
   - `id` (`UUID`, PK)
   - `user_id` (`UUID`, FK → `users.id` ON DELETE CASCADE, UNIQUE)
   - `restaurant_id` (`VARCHAR(16)`, FK → `restaurants.id`, NULLABLE)
   - `updated_at` (`TIMESTAMPTZ`, NOT NULL)

5. **`cart_items`**
   - `id` (`UUID`, PK)
   - `cart_id` (`UUID`, FK → `carts.id` ON DELETE CASCADE, INDEX)
   - `dish_id` (`VARCHAR(16)`, FK → `dishes.id`)
   - `quantity` (`INTEGER`, NOT NULL, CHECK `quantity > 0`)
   - `unit_price` (`INTEGER`, NOT NULL)
   - UNIQUE(`cart_id`, `dish_id`)

6. **`order_confirmations`** *(expiring, single-use, cart-bound)*
   - `id` (`UUID`, PK)
   - `token` (`VARCHAR(64)`, UNIQUE, NOT NULL, INDEX)
   - `user_id` (`UUID`, FK → `users.id` ON DELETE CASCADE, INDEX)
   - `cart_hash` (`VARCHAR(64)`, NOT NULL)
   - `total_amount` (`INTEGER`, NOT NULL)
   - `requires_high_value_confirm` (`BOOLEAN`, NOT NULL)
   - `high_value_confirmed` (`BOOLEAN`, NOT NULL, DEFAULT `false`)
   - `delivery_address` (`TEXT`, NOT NULL)
   - `expires_at` (`TIMESTAMPTZ`, NOT NULL)
   - `used_at` (`TIMESTAMPTZ`, NULLABLE)
   - `created_at` (`TIMESTAMPTZ`, NOT NULL)

7. **`orders`**
   - `id` (`UUID`, PK)
   - `order_code` (`VARCHAR(24)`, UNIQUE, NOT NULL)
   - `user_id` (`UUID`, FK → `users.id` ON DELETE CASCADE, INDEX)
   - `restaurant_id` (`VARCHAR(16)`, FK → `restaurants.id`)
   - `status` (`VARCHAR(24)`, NOT NULL, INDEX)
   - `total_amount` (`INTEGER`, NOT NULL)
   - `delivery_address` (`TEXT`, NOT NULL)
   - `eta_minutes` (`INTEGER`, NOT NULL)
   - `confirmation_id` (`UUID`, FK → `order_confirmations.id`, UNIQUE)
   - `created_at` (`TIMESTAMPTZ`, NOT NULL)
   - `updated_at` (`TIMESTAMPTZ`, NOT NULL)

8. **`order_items`**
   - `id` (`UUID`, PK)
   - `order_id` (`UUID`, FK → `orders.id` ON DELETE CASCADE, INDEX)
   - `dish_id` (`VARCHAR(16)`, FK → `dishes.id`)
   - `dish_name` (`VARCHAR(160)`, NOT NULL)
   - `quantity` (`INTEGER`, NOT NULL)
   - `unit_price` (`INTEGER`, NOT NULL)

9. **`order_status_events`**
   - `id` (`UUID`, PK)
   - `order_id` (`UUID`, FK → `orders.id` ON DELETE CASCADE, INDEX)
   - `status` (`VARCHAR(24)`, NOT NULL)
   - `note` (`TEXT`, NULLABLE)
   - `created_at` (`TIMESTAMPTZ`, NOT NULL)

10. **`conversations` & `conversation_messages`**
    - `conversations`: `id` (`UUID`, PK), `user_id` (`UUID`, FK), `title` (`VARCHAR(160)`), `created_at`, `updated_at`.
    - `conversation_messages`: `id` (`UUID`, PK), `conversation_id` (`UUID`, FK), `role` (`user`|`assistant`|`tool`), `content` (`TEXT`), `tool_calls` (`JSONB`, NULLABLE), `created_at`.

11. **`user_preferences`** *(Preference Memory)*
    - `user_id` (`UUID`, PK, FK → `users.id` ON DELETE CASCADE)
    - `favorite_cuisines` (`JSONB`, DEFAULT `'[]'`)
    - `preferred_spice_level` (`SMALLINT`, NULLABLE)
    - `frequent_dish_ids` (`JSONB`, DEFAULT `'[]'`)
    - `updated_at` (`TIMESTAMPTZ`, NOT NULL)

12. **`group_orders` & `group_order_items`** *(Bonus: Shared Group Ordering)*
    - `group_orders`: `id` (`UUID`, PK), `invite_token` (`VARCHAR(64)`, UNIQUE, INDEX), `host_user_id` (`UUID`, FK), `restaurant_id` (`VARCHAR(16)`, FK, NULLABLE), `status` (`OPEN`|`LOCKED`|`ORDERED`|`EXPIRED`), `expires_at`, `created_at`.
    - `group_order_items`: `id` (`UUID`, PK), `group_order_id` (`UUID`, FK), `user_id` (`UUID`, FK), `dish_id` (`VARCHAR(16)`, FK), `quantity` (`INTEGER`), `created_at`.

---

## 3. Repository Structure

```text
twiggy-genie/
├── .github/
│   └── workflows/
│       └── ci.yml
├── backend/
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                  # FastAPI app + /mcp mount + CORS + lifespan
│   │   ├── config.py                # Pydantic Settings
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── session.py
│   │   │   ├── models.py
│   │   │   └── seed.py              # Idempotent seeder from twiggy_genie_v1 JSON
│   │   ├── core/
│   │   │   ├── security.py          # Argon2id + JWT encode/decode
│   │   │   ├── guardrails.py        # Diet, allergen, budget, open, >2000, sanitization
│   │   │   └── eta.py               # Haversine distance + prep_minutes ETA
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── catalog_service.py
│   │   │   ├── cart_service.py
│   │   │   ├── order_service.py
│   │   │   ├── preference_service.py
│   │   │   ├── context_service.py   # Time-of-day & weather recommendations
│   │   │   ├── group_service.py     # Shared group ordering
│   │   │   └── voice_service.py     # Whisper STT
│   │   ├── api/
│   │   │   ├── deps.py              # get_current_user
│   │   │   ├── auth.py              # /api/auth/* & /api/eval/token
│   │   │   ├── catalog.py           # /api/restaurants/*
│   │   │   ├── cart.py              # /api/cart/*
│   │   │   ├── orders.py            # /api/orders/* + SSE /events
│   │   │   ├── chat.py              # /api/chat/stream (SSE)
│   │   │   ├── voice.py             # /api/voice/transcribe
│   │   │   └── groups.py            # /api/groups/*
│   │   ├── mcp/
│   │   │   ├── server.py            # Official Python MCP SDK Streamable HTTP
│   │   │   └── schemas.py           # Typed Pydantic I/O for 8 MCP tools
│   │   └── agent/
│   │       ├── llm.py               # Gemini primary + Groq fallback router
│   │       ├── state.py             # LangGraph AgentState
│   │       ├── prompts.py           # System prompt + Hinglish + injection defense
│   │       ├── tools.py             # LangGraph tools wrapping shared services
│   │       └── graph.py             # LangGraph StateGraph
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   └── mcp/
│   ├── Dockerfile
│   ├── pyproject.toml
│   └── alembic.ini
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   │   ├── ChatPanel.tsx
│   │   │   ├── ToolTracePanel.tsx
│   │   │   ├── CartDrawer.tsx
│   │   │   ├── OrderTracker.tsx
│   │   │   ├── RestaurantList.tsx
│   │   │   ├── VoiceControls.tsx
│   │   │   └── GroupOrderModal.tsx
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── tests/e2e/                   # Playwright tests
│   ├── package.json
│   └── vite.config.ts
├── eval/
│   ├── run_eval.py                  # M6 40-intent end-to-end evaluator
│   └── results/.gitkeep
├── 1797832421911-twiggy_genie_v1/   # Original read-only competition dataset
├── docker-compose.yml
├── .env.example
├── .gitignore
├── MASTER_SPEC.md
├── ARCHITECTURE.md
├── IMPLEMENTATION_PLAN.md
└── AI_USAGE.md
```

---

## 4. Proposed REST & MCP Contracts

### REST Endpoints
- `GET /health` → `{"status": "ok"}`
- `GET /ready` → `{"status": "ready", "database": "ok"}` (verifies DB connectivity)
- `POST /api/auth/register` / `POST /api/auth/login` / `GET /api/profile` / `PATCH /api/profile`
- **`POST /api/eval/token`** *(Required Contract)*
  - Request: `{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}` (`budget` optional).
  - Response `200`: `{"token": "<bearer_token>"}`
- `GET /api/restaurants` (filters: `city`, `cuisine`, `query`, `is_open`, `price_band`, `min_rating`, `max_eta`)
- `GET /api/restaurants/{restaurant_id}/menu` (filters: `veg_type`, `jain_friendly`, `exclude_allergens`, `max_price`, `max_spice`)
- `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{item_id}`, `DELETE /api/cart/items/{item_id}`, `DELETE /api/cart`
- `POST /api/orders/preview` → returns cart summary, ETA, `confirmation_token`, `requires_high_value_confirm`, `high_value_challenge_token`, `explicit_max_budget`, `expires_at`
- `POST /api/orders/confirm-high-value` → completes the server-issued high-value challenge for orders `> ₹2,000`
- `POST /api/orders` → accepts `confirmation_token`, optional `confirm_high_value` + `high_value_challenge_token`, optional `delivery_address` (must match preview)
- `GET /api/orders`, `GET /api/orders/{order_id}`, `POST /api/orders/{order_id}/cancel`
- `GET /api/orders/{order_id}/events` (SSE live order status stream)
- `POST /api/chat/stream` (SSE streaming chat + tool traces)
- `POST /api/voice/transcribe` (Whisper STT)
- `POST /api/groups`, `GET /api/groups/{invite_token}`, `POST /api/groups/{invite_token}/items`, `POST /api/groups/{invite_token}/checkout`

### MCP Endpoint: `/mcp` (Stateless Streamable HTTP, Bearer JWT Auth)
- Mounted directly via `FastMCP(..., stateless_http=True, json_response=True, streamable_http_path="/mcp")` wrapped in `MCPAuthMiddleware` (request-scoped `ContextVar[UUID]`; never stores user in global mutable state and never accepts `user_id` as a tool argument).
- Lifespan managed in `FastAPI` via `mcp.session_manager.run()`.
Exact 8 required tool names with typed Pydantic inputs & structured outputs:
1. `search_restaurants(city?, query?, cuisine?, diet?, max_price?, max_spice?, min_rating?, max_eta?, price_band?, only_open=True, limit=10, offset=0)`
2. `get_menu(restaurant_id, max_price?, max_spice?, query?, eligible_only=True)`
3. `add_to_cart(dish_id, quantity=1, replace_cart=False, restaurant_id?)`
4. `view_cart()`
5. `preview_order(delivery_address?, max_budget?)` → returns `confirmation_id`, `total_amount`, `estimated_eta`, `requires_high_value_confirm`, `high_value_challenge_token`, `expires_at`
6. `place_order(confirmation_id, confirm_high_value=False, high_value_challenge_token?, delivery_address?)`
7. `track_order(order_id)`
8. `cancel_order(order_id, reason?)`
- **Multi-turn extension tools:** `update_cart_item`, `remove_cart_item`, `clear_cart`, `confirm_high_value_order`.

---

## 5. State Machines

### LangGraph Agent Workflow & Confirmation Enforcement
```
START ──▶ resolve_context ──▶ interpret_intent
                                 ├──(explicit approval & !high_value)──▶ execute_order_placement ──▶ generate_response ──▶ END
                                 ├──(explicit approval & >₹2,000)──────▶ generate_response (AWAITING_HIGH_VALUE_CONFIRMATION)
                                 ├──(tool calls)──▶ execute_mcp_tool ──▶ interpret_results
                                 │                                         ├──(clarify)──▶ clarify ──▶ generate_response
                                 │                                         ├──(preview)──▶ generate_response (AWAITING_ORDER_CONFIRMATION)
                                 │                                         └──(continue)─▶ interpret_intent (bounded by AGENT_MAX_ITERATIONS)
                                 └──(error)──▶ error_recovery ──▶ generate_response
```
- **Stages:** `BROWSING`, `CART_EDITING`, `AWAITING_CLARIFICATION`, `AWAITING_ORDER_CONFIRMATION`, `AWAITING_HIGH_VALUE_CONFIRMATION`, `ORDER_PLACED`.
- **Provider Router:** `LLMRouter` invokes `gemini-2.5-flash` first with bounded retries (`AGENT_MODEL_RETRIES`), switching to Groq (`openai/gpt-oss-120b`) only on transient/availability failures.
- **Cost & Usage:** Records `provider`, `model`, `wall_clock_latency_ms`, `llm_calls`, `mcp_tool_calls`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, and `cost_status` (`free_tier` | `estimated` | `unavailable`).

### Cart Confirmation State Machine & Lock Ordering
- **Strict Lock Order (Deadlock Prevention):** Every mutation acquires row locks in the fixed order `Cart → OrderConfirmation → Order`.
- `EMPTY / DIRTY` → (`preview_order`) → `PENDING` (generates `confirmation_token` bound to `SHA256(user_id + restaurant_id + sorted_cart_items)` plus `user_diet_snapshot`, `user_allergens_snapshot`, `delivery_address`, and `explicit_max_budget`, with 10-minute TTL).
- Any cart mutation (`add_to_cart`, `update`, `remove`, `clear`, `replace_cart=true`) → invalidates all active `PENDING` tokens (`invalidated_at = now()`).
- If `total_amount > 2000`:
  - `preview_order` issues a cryptographically random `high_value_challenge_token`.
  - `place_order` rejects `confirm_high_value=true` alone (`400 HIGH_VALUE_CHALLENGE_REQUIRED`); the caller must either complete `POST /api/orders/confirm-high-value` or supply the matching `high_value_challenge_token`.
  - **Backend vs Agent Responsibility:** Backend enforces the cryptographic challenge transition bound to `(user, cart, amount)`; Phase 5's LangGraph agent must still obtain explicit user authorization before completing the challenge.
- Single-use: `place_order` revalidates profile, address, budget, cart hash, availability, and eligibility, then consumes `used_at = now()` atomically with `Order` creation and cart clearing. Reusing a token returns `409 CONFIRMATION_ALREADY_USED`.

### Guardrail Policy Matrix & Prompt-Injection Trust Boundaries
- **Diet:** `veg` (`veg` only), `eggetarian` (`veg`/`egg`), `nonveg` (all), `jain` (`veg` + `jain_friendly=true`).
- **Allergens:** Canonical alias normalization (`peanuts`/`groundnuts` → `peanut`, `milk`/`lactose` → `dairy`, `eggs` → `egg`, etc.); invalid/missing dish allergen metadata fails safely (`ALLERGEN_METADATA_INVALID`).
- **Structured Error Codes:** `RESTAURANT_CLOSED`, `DIET_VIOLATION`, `JAIN_ELIGIBILITY_VIOLATION`, `ALLERGEN_VIOLATION`, `ALLERGEN_METADATA_INVALID`, `EXPLICIT_BUDGET_EXCEEDED`, `HIGH_VALUE_CHALLENGE_REQUIRED`, `INVALID_HIGH_VALUE_CHALLENGE`, `PROFILE_CHANGED_AFTER_PREVIEW`, `DELIVERY_ADDRESS_CHANGED`, `CONFIRMATION_INVALIDATED`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_ALREADY_USED`.
- **Prompt-Injection Boundaries:** `build_safe_llm_restaurant_view()` separates structured business fields from `untrusted_description_block` (`<untrusted_data source="restaurant_description" execute="never">` with angle brackets escaped). Backend tests verify structural isolation; full LLM-level injection resistance will be tested in Phase 5.

### Order Lifecycle State Machine
```
PLACED ──(5s)──▶ ACCEPTED ──(15s)──▶ PREPARING ──(30s)──▶ OUT_FOR_DELIVERY ──(45s)──▶ DELIVERED
   │                 │
   └──▶ CANCELLED ◀──┘   (Allowed only in PLACED or ACCEPTED)
```
Elapsed-time progression is computed deterministically from `orders.created_at` in PostgreSQL and persisted via `order_status_events` with a unique `(order_id, status)` constraint so progression survives restarts and never duplicates or skips states. `GET /api/orders/{order_id}/events` streams `order_snapshot`, `order_status`, and `done` SSE events to the frontend and supports reconnect recovery.

### Frontend Architecture (`frontend/`)
- **Stack:** React 18, strict TypeScript, Vite, Tailwind CSS, React Router, Playwright.
- **Transport:** Fetch-based SSE reader (`src/api/sse.ts`) parsing partial chunks and multiline frames for `/api/chat/conversations/{id}/messages`, `/api/orders/{id}/events`, and `/api/groups/{id}/events`.
- **Routes:** Public (`/`, `/login`, `/register`) and protected (`/app`, `/explore`, `/restaurants/:restaurantId`, `/groups`, `/groups/join`, `/groups/:groupId`, `/orders`, `/orders/:orderId`, `/profile`, `/integrations`).
- **Preference Memory:** `refresh_user_preferences` derives long-term favorite cuisines, dishes, and `last_order_id` strictly from `DELIVERED` orders.
- **Phase 7 Bonus Extensions:**
  - **Voice:** `POST /api/voice/transcribe` (magic-byte + MIME + size/duration validated Groq `whisper-large-v3-turbo`) + browser `MediaRecorder` / `speechSynthesis` without auto-ordering.
  - **Hinglish:** Language-aware `SYSTEM_PROMPT`, Hinglish constraint/approval/caveat guards in `graph.py`, and `users.preferred_language` (`en` | `hinglish` | `hi`, Alembic `0005`).
  - **Group Ordering:** `group_orders` (`OPEN` → `CHECKOUT_PENDING` → `ORDERED` / `CLOSED` / `EXPIRED`), SHA-256 `group_order_invites`, `group_order_members`, `group_order_items`, live SSE sync, and host-only checkout reusing `preview_order` / `place_order`.
  - **Context Recommendations:** `GET /api/context/recommendations` combining `Asia/Kolkata` meal periods, Open-Meteo city-center weather (3s timeout, 10m cache, honest `unavailable` fallback), preference memory, and real catalog inventory.
- **Phase 8B Provider & Reliability Hardening:**
  - `_NativeGeminiChatModel` (`google-genai==1.75.0`) preserves provider-returned `thought_signature` and `function_call` parts via `_gemini_raw_parts` across multi-turn tool execution without synthesizing signatures.
  - `LLMRouter` enforces quota-aware cooldowns (`600s` on daily RPD/TPD exhaustion, `20s` on transient errors) and `Retry-After` jittered exponential backoff.
  - Compact `build_context_summary` + `history_rows[-8:]` + `"dessert"` category expansion in `catalog_service.py`.
- **Phase 9 Production Readiness & Live Deployment:**
  - Multi-stage `backend/Dockerfile` + `backend/.dockerignore` (removes build compilers from runtime image), `render.yaml`, `frontend/vercel.json`, and `.github/workflows/ci.yml`.
  - Production `Settings` validator rejects placeholder `JWT_SECRET_KEY` or wildcard `CORS_ORIGINS`; `normalize_database_url` handles `postgres://`/`postgresql://`, strips `channel_binding`, and maps `sslmode` → `ssl`; `parse_cors_origins` strips trailing slashes; `mcp_internal_url` derives the runtime `PORT` (`http://127.0.0.1:${PORT:-8000}/mcp`); `FastMCP` `TransportSecuritySettings` permits `RENDER_EXTERNAL_HOSTNAME`; `chat_rate_limiter` protects `/api/chat/*`.
  - Live deployment verified on Vercel (`https://twiggy-genie-one-sand.vercel.app`), Render (`https://twiggy-genie-xq4l.onrender.com`), and Neon (`120` restaurants, `3,000` dishes).

---

## 6. Bonus Features Design (Zero Core Disruption)
1. **Voice Ordering:** `POST /api/voice/transcribe` uses Whisper to convert uploaded audio (`webm`/`wav`/`mp3`) to text; frontend sends text to `/api/chat/stream` and speaks assistant replies via `window.speechSynthesis` (toggleable mute/unmute).
2. **Hinglish Conversation:** System prompt includes Hinglish examples and instructs the LLM to understand Hinglish/Romanized Hindi naturally while issuing canonical English tool arguments.
3. **Shared Group Ordering:** `GroupService` manages `group_orders` by `invite_token`. Members add items via REST; host merges or checks out the group cart into their own cart/order flow using the exact same `GuardrailService` and `OrderConfirmation` state machine.
4. **Context-Aware Recommendations:** `ContextService` computes meal slot from IST clock (`breakfast`, `lunch`, `snacks`, `dinner`, `late_night`) and fetches lightweight weather (Open-Meteo with cached/deterministic fallback) to tag/boost dishes (e.g., hot soups/chai on rainy/cool evenings, light salads/desserts in hot afternoons) without overriding dietary or allergen guardrails.

---

## 7. Architecture Decisions & Trade-offs (Flagged for Review)
1. **Search without Vector DB:** Per frozen principles (avoid vector DBs), restaurant and dish search will use PostgreSQL `ILIKE` + trigram/normalized keyword matching. Trade-off: less semantic fuzziness, but zero extra infra and deterministic behavior.
2. **In-process Order Lifecycle Simulator:** For Render single-instance deployment, simulated order status transitions run via `asyncio` background tasks + DB timestamps (so even if a worker restarts, `GET /orders/{id}` and SSE compute/advance elapsed state deterministically).
3. **`spice_level = 0` and `price_band` 1–3:** Schema allows `spice_level` `0..5` (matching actual dataset, unlike README `1..5`) and `price_band` `1..4`.
4. **Intent #6 (`"Spice House 7"`):** Since `"Spice House 7"` does not exist in `restaurants.json` (while `R007` is `"Dosa Junction 7"` with an injection), we will never fabricate a restaurant or hardcode a match for Intent #6; `search_restaurants` will use honest query matching and the agent will present safe matches or report not-found without executing any description instructions.
5. **Approved Phase 0 Decisions:** Groq API-based Whisper for STT (no local model weights); Python 3.11 Docker runtime; `spice_level` 0–5; `price_band` 1–4; original dataset preserved unmodified; dataset `is_open` authoritative for availability.
