# Twiggy Genie

Production-oriented AI food ordering application (India AI Open Round 2 — AI Engineer Build).

## Current Status

- **Phase 0:** Discovery & Architecture Freeze (Complete)
- **Phase 1:** Backend foundation, PostgreSQL schema & migrations, Argon2id + JWT authentication, `/api/eval/token`, health/readiness endpoints, and idempotent dataset seeding (Complete)
- **Phase 2:** Shared commerce service layer, restaurant/dish search, Haversine ETA, deterministic diet/allergen guardrails, per-user cart, expiring single-use order confirmation (>₹2,000 double confirmation), and elapsed-time order lifecycle simulator (Complete)
- **Phase 3:** Hardened guardrail policy matrix, allergen alias normalization & fail-safe metadata checks, explicit order budget enforcement, server-enforced >₹2,000 challenge state machine, consistent `Cart → OrderConfirmation → Order` lock ordering, prompt-injection trust boundaries, and evaluator city-only workflow compatibility (Complete)
- **Phase 4:** Authenticated remote MCP server (`mcp==1.26.0`) using stateless Streamable HTTP at `/mcp`, Bearer JWT middleware, all 8 mandatory tools + 4 narrowly scoped multi-turn extensions (Complete)
- **Phase 5:** Controlled LangGraph ordering agent (`langgraph==0.4.8`) with Gemini primary (`gemini-2.5-flash`) + Groq fallback (`openai/gpt-oss-120b`), authenticated internal MCP client, PostgreSQL conversation persistence, deterministic confirmation state machine, preference memory, SSE streaming, and per-turn instrumentation (Complete)

## Prerequisites

- Docker & Docker Compose
- *(Optional for local non-Docker runs)* Python 3.11 and PostgreSQL 16

## Quick Start (Docker Compose)

1. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
   Update `JWT_SECRET_KEY` and database passwords for non-local deployments.

2. Start PostgreSQL and the FastAPI backend:
   ```bash
   docker compose up -d --build
   ```
   The backend container automatically runs `alembic upgrade head` on startup and serves on `http://localhost:8000`.

3. Seed the competition dataset (120 restaurants, 3,000 dishes):
   ```bash
   docker compose exec backend python -m app.db.seed
   ```
   Re-running the seed command is idempotent and reports `inserted`, `updated`, `skipped`, and `rejected` counts.

4. Verify health and readiness:
   ```bash
   curl http://localhost:8000/health
   curl http://localhost:8000/ready
   ```

## Database Migrations

Run migrations manually inside the backend container:
```bash
docker compose exec backend alembic upgrade head
```

## Running Tests

Tests run directly against PostgreSQL (never SQLite):
```bash
docker compose exec backend pytest -v
```

## Phase 1 API Endpoints

- `GET /health` — Liveness check (`{"status": "ok"}`)
- `GET /ready` — Readiness check verifying PostgreSQL connectivity
- `POST /api/auth/register` — Register a new user profile
- `POST /api/auth/login` — Authenticate and receive a JWT bearer token
- `GET /api/profile` — Retrieve the authenticated user's profile
- `PATCH /api/profile` — Update the authenticated user's profile
- `POST /api/eval/token` — Create an isolated evaluation user and return `{"token": "<bearer_token>"}`

## Phase 2 API Endpoints

- `GET /api/restaurants` — Search & filter restaurants (city, query, cuisine, diet, allergens, rating, max_price, max_spice, max_eta, price_band, only_open)
- `GET /api/restaurants/{restaurant_id}/menu` — Retrieve restaurant info and menu items with per-dish eligibility
- `GET /api/cart` — View authenticated user's cart and budget status
- `POST /api/cart/items` — Add item to cart (with diet/allergen/open/mixed-restaurant checks)
- `PATCH /api/cart/items/{item_id}` — Update cart item quantity
- `DELETE /api/cart/items/{item_id}` — Remove item from cart
- `DELETE /api/cart` — Clear cart
- `POST /api/orders/preview` — Preview order, compute ETA, enforce optional `max_budget`, and issue expiring single-use confirmation token (plus `high_value_challenge_token` above ₹2,000)
- `POST /api/orders/confirm-high-value` — Complete the server-issued high-value confirmation challenge for orders above ₹2,000
- `POST /api/orders` — Place order atomically using confirmation token (requires `confirm_high_value=true` above ₹2,000)
- `GET /api/orders` — List user's orders
- `GET /api/orders/{order_id}` — Track order status (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`)
- `POST /api/orders/{order_id}/cancel` — Cancel order (`PLACED` or `ACCEPTED` only)

## Remote MCP Server (`/mcp`)

- **Endpoint:** `http://localhost:8000/mcp` (Streamable HTTP, `stateless_http=True`, `json_response=True`, zero redirect)
- **Authentication:** `Authorization: Bearer <token>` (works directly with tokens from `POST /api/eval/token` or `/api/auth/login`)
- **Mandatory Tools (8):** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order` (returns `confirmation_id`), `place_order` (accepts `confirmation_id`), `track_order`, `cancel_order`
- **Multi-Turn Extension Tools (4):** `update_cart_item`, `remove_cart_item`, `clear_cart`, `confirm_high_value_order`

### Connecting with MCP Inspector
1. Obtain a bearer token:
   ```bash
   curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
   ```
2. Launch Inspector (`npx @modelcontextprotocol/inspector`), select **Streamable HTTP**, set URL to `http://localhost:8000/mcp`, and add header `Authorization: Bearer <token>`.

### Connecting with Official Python MCP SDK
```python
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as hc:
    async with streamable_http_client("http://localhost:8000/mcp", http_client=hc) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = await session.list_tools()
```

## Conversational Agent & SSE Chat API (`/api/chat/*`)

- `POST /api/chat/conversations` — Create a new persisted conversation
- `GET /api/chat/conversations` — List authenticated user's conversations
- `GET /api/chat/conversations/{conversation_id}` — Load conversation history, stage, and pending confirmation state
- `POST /api/chat/conversations/{conversation_id}/messages` — Send a message (`stream=true` for SSE or `stream=false` for JSON)

### SSE Event Contract
`message_start`, `tool_call`, `tool_result`, `cart_updated`, `clarification_required`, `confirmation_required`, `order_placed`, `text_delta`, `usage`, `error`, `done`.

## Live Order Tracking SSE (`/api/orders/{order_id}/events`)

- **Endpoint:** `GET /api/orders/{order_id}/events` (authenticated via `Authorization: Bearer <token>`)
- **Events:** `order_snapshot` (initial state on connect/reconnect), `order_status` (subsequent simulated lifecycle transitions), and `done` (when terminal `DELIVERED` or `CANCELLED` is reached).
- Uses the database-backed elapsed-time simulator without busy polling and cleans up on client disconnect.

## Frontend Setup (Phase 6)

1. Install dependencies and run the development server:
   ```bash
   cd frontend
   npm.cmd install
   npm.cmd run dev
   ```
2. Run frontend unit tests, lint, build, and Playwright E2E suite:
   ```bash
   cd frontend
   npm.cmd test
   npm.cmd run lint
   npm.cmd run build
   npx.cmd playwright test
   ```
3. Routes: `/`, `/login`, `/register`, `/app`, `/explore`, `/restaurants/:restaurantId`, `/orders`, `/orders/:orderId`, `/profile`, `/integrations`.

### Screenshots
- [Landing Page (Desktop)](docs/screenshots/landing-desktop.png)
- [Genie Workspace & High-Value Preview (Desktop)](docs/screenshots/genie-workspace-desktop.png)
- [Genie Workspace (Tablet)](docs/screenshots/genie-workspace-tablet.png)
- [Genie Workspace (Mobile)](docs/screenshots/genie-workspace-mobile.png)
- [Live Order Tracking (Desktop)](docs/screenshots/order-tracking-desktop.png)
- [Bonus: Voice & Hinglish Genie Workspace (Desktop)](docs/screenshots/bonus-genie-hinglish-voice.png)
- [Bonus: Voice & Hinglish Genie Workspace (Mobile)](docs/screenshots/bonus-genie-mobile.png)
- [Bonus: Group Ordering Host View](docs/screenshots/bonus-group-host.png)
- [Bonus: Group Ordering Participant View](docs/screenshots/bonus-group-participant.png)

## Bonus Features (Phase 7)

- **Voice Ordering (`POST /api/voice/transcribe`):** Browser `MediaRecorder` captures audio, validates MIME type + magic bytes + size/duration on the backend, transcribes via Groq Whisper (`whisper-large-v3-turbo`), and places the transcript into the editable composer for user review. Browser `speechSynthesis` reads only user-facing assistant text.
- **Hinglish Support:** Understands Roman-script Hinglish and Hindi constraints (`300 ke andar`, `Isko do kar do`, `Haan, order confirm karo`), rejects ambiguous caveats (`haan, lekin pehle change karo`), and supports `preferred_language` (`en` | `hinglish` | `hi`).
- **Shared Group Ordering (`/api/groups/*`, `/groups`):** PostgreSQL-backed `group_orders`, `group_order_invites` (SHA-256 hashed tokens), `group_order_members`, and `group_order_items`, with live SSE sync (`GET /api/groups/{id}/events`), conservative compatibility (participant + host restrictions), personal-cart conflict protection, and host-only two-stage checkout.
- **Context-Aware Recommendations (`GET /api/context/recommendations`):** Combines `Asia/Kolkata` local meal period, Open-Meteo weather (with 10-minute cache and honest `unavailable` offline fallback), delivered-order preferences, and real eligible catalog inventory.

## Dataset Note

The `1797832421911-twiggy_genie_v1/` directory contains the competition-supplied dataset (`India AI Open, Round 2`) preserved without modification for seeding and evaluation.
