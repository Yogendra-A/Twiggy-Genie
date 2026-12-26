# Twiggy Genie

Conversational AI food ordering platform powered by authenticated Model Context Protocol (MCP) tools, LangGraph orchestration, and deterministic safety guardrails.

[![CI](https://github.com/Yogendra-A/Twiggy-Genie/actions/workflows/ci.yml/badge.svg)](https://github.com/Yogendra-A/Twiggy-Genie/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115.6-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=black)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-111827)

- **Live Web App:** https://twiggy-genie-one-sand.vercel.app
- **Backend API & Swagger Docs:** https://twiggy-genie-xq4l.onrender.com/docs
- **Public MCP Endpoint:** `https://twiggy-genie-xq4l.onrender.com/mcp`
- **Architecture & Design:** [ARCHITECTURE.md](ARCHITECTURE.md) | **MCP Integration:** [MCP Integration](#mcp-integration) | **Deployment Guide:** [DEPLOYMENT.md](DEPLOYMENT.md)

---

## Overview

Twiggy Genie is an end-to-end conversational food ordering application built for the India AI Open Round 2 (AI Engineer Build). Instead of letting an LLM query a database directly or execute unguarded mutations, the agent discovers restaurants, inspects menus, manages carts, previews orders, and places orders exclusively through an authenticated remote MCP server backed by a shared PostgreSQL commerce layer.

What distinguishes Twiggy Genie:
- **Natural-language discovery and multi-turn ordering:** Supports multi-turn constraints (diet, allergies, spice level, max price, delivery ETA), cart edits, and Hinglish / Romanized Hindi conversations.
- **Shared commerce operations over MCP:** Both the REST API and the LangGraph agent invoke the same transactional service layer via authenticated Streamable HTTP MCP tools.
- **Deterministic safety enforcement:** Dietary rules (`veg`, `eggetarian`, `jain`, `nonveg`), normalized allergen checks, open-restaurant validation, and explicit budget limits are enforced in backend code rather than prompts alone.
- **Explicit order confirmation state machine:** Every order requires a server-issued, single-use, cart-bound `confirmation_id` from `preview_order`, plus a separate challenge confirmation for orders above ₹2,000.

All restaurants (`120`), dishes (`3,000`), delivery ETAs (Haversine distance + dish prep time), and order lifecycle transitions (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`) operate on the competition dataset and a simulated commerce workflow—no real payments or third-party deliveries are executed.

---

## Product Screenshots

| Genie Workspace & High-Value Preview | Live Order Tracking |
|---|---|
| ![Genie Workspace and High-Value Preview](docs/screenshots/genie-workspace-desktop.png) | ![Live Order Tracking](docs/screenshots/order-tracking-desktop.png) |
| *Main Genie workspace with live cart, MCP tool traces, and two-stage >₹2,000 order confirmation.* | *Real-time SSE order lifecycle timeline (`PLACED` → `DELIVERED`) with cancellation support.* |

| Shared Group Ordering | Mobile Workspace (`390px`) |
|---|---|
| ![Shared Group Ordering](docs/screenshots/bonus-group-host.png) | ![Mobile Genie Workspace](docs/screenshots/genie-workspace-mobile.png) |
| *Host view for shared group ordering with invite link, member contributions, and live SSE sync.* | *Responsive mobile layout with accessible cart drawer and collapsible history.* |

---

## Features

### Core Platform
- **Authentication & Profiles:** Argon2id password hashing, expiring HS256 JWT bearer tokens, registration/login (`/api/auth/*`), profile management (`/api/profile`), and isolated evaluator token issuance (`POST /api/eval/token`).
- **Restaurant & Dish Discovery:** Parameterized PostgreSQL search across 120 restaurants and 3,000 dishes with city, cuisine, partial name, diet, allergen, rating, price, spice (`0–5`), price band (`1–4`), and simulated ETA filters.
- **Cart & Order Simulation:** Per-user persistent carts with single-restaurant enforcement, server-authoritative monetary integer totals, and an elapsed-time order simulator surviving backend restarts.

### AI Agent
- **LangGraph Orchestration:** Controlled `StateGraph` with explicit stages (`BROWSING`, `CART_EDITING`, `AWAITING_CLARIFICATION`, `AWAITING_ORDER_CONFIRMATION`, `AWAITING_HIGH_VALUE_CONFIRMATION`, `ORDER_PLACED`).
- **Provider Routing:** Native `google-genai` Gemini primary (`gemini-2.5-flash`) preserving `thought_signature` tool-call metadata, with quota-aware cooldowns and Groq (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`) fallback.
- **Multi-Turn Memory & Streaming:** PostgreSQL-persisted conversation state, delivered-order preference memory, incremental SSE streaming (`text_delta`, `tool_call`, `tool_result`, `confirmation_required`, `order_placed`, `usage`, `done`), and collapsible MCP tool traces.

### Safety
- **Deterministic Guardrails:** Mandatory server-side enforcement of diet, normalized allergen aliases (e.g., `peanuts` → `peanut`), fail-safe allergen metadata checks, `is_open` availability, and explicit `max_budget`.
- **Confirmation Hardening:** Cryptographically random, expiring, single-use `confirmation_id` bound to `(user, cart_hash, total, profile_snapshot, delivery_address)`, invalidated on any cart mutation, with `Cart → OrderConfirmation → Order` row lock ordering.
- **High-Value & Prompt-Injection Boundaries:** Server-issued `high_value_challenge_token` required above ₹2,000; untrusted restaurant descriptions wrapped in `<untrusted_data execute="never">` blocks and isolated from tool/order execution.

### Additional Functionality
- **Voice Ordering:** Browser `MediaRecorder` audio capture validated on `POST /api/voice/transcribe` (MIME, magic bytes, size, duration) using Groq Whisper (`whisper-large-v3-turbo`), placing transcripts into the editable composer for review, paired with browser `speechSynthesis` playback.
- **Hinglish Support:** Language-aware agent prompts, ambiguity/caveat guards (rejecting `"haan, lekin pehle change karo"` as final approval), and `preferred_language` (`en` | `hinglish` | `hi`).
- **Shared Group Ordering:** Invite-link group sessions (`OPEN` → `CHECKOUT_PENDING` → `ORDERED`/`CLOSED`/`EXPIRED`) with live SSE cart sync, conservative compatibility (participant + host restrictions), and host-only two-stage checkout.
- **Context-Aware Recommendations & Live Tracking:** `GET /api/context/recommendations` combining `Asia/Kolkata` meal periods, Open-Meteo weather (10-minute cache with honest `unavailable` fallback), and delivered-order history; `GET /api/orders/{order_id}/events` for live SSE order updates.

---

## Architecture

```mermaid
flowchart LR
    User["Browser User (Vercel SPA)"] -->|HTTPS + JWT / SSE| API["FastAPI Backend (Render)"]
    ExtMCP["External MCP Client"] -->|Streamable HTTP + Bearer JWT| MCP["/mcp Server (FastMCP)"]

    subgraph Render["FastAPI Application"]
        API --> Auth["JWT Auth & Rate Limiters"]
        MCP --> MCPAuth["MCPAuthMiddleware (ContextVar)"]
        API --> Agent["LangGraph StateGraph"]
        Agent -->|Bearer JWT| InternalMCP["Internal MCP Client (/mcp)"]
        InternalMCP --> MCP
        Agent --> Router["LLMRouter (Native Gemini + Groq Fallback)"]
        MCPAuth --> Guard["Deterministic Guardrails"]
        Auth --> Guard
        Guard --> Services["Shared Commerce, Group & Order Services"]
    end

    Router -->|HTTPS| Gemini["Google Gemini API"]
    Router -->|HTTPS| Groq["Groq API (Chat + Whisper STT)"]
    Services -->|asyncpg + TLS| Neon[("Neon PostgreSQL 18")]
    Services -->|HTTPS 3s timeout| Weather["Open-Meteo Weather API"]
```

For the full database schema (17 tables across Alembic migrations `0001`–`0005`), confirmation state machine, and trade-offs, see [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 18.3, TypeScript 5.6, Vite 6.0, Tailwind CSS 3.4, React Router 7.1, Lucide React |
| **Backend & MCP** | Python 3.11, FastAPI 0.115.6, Uvicorn 0.34, SQLAlchemy 2.0 (asyncpg), Alembic 1.14, Pydantic 2.11, Official MCP Python SDK 1.26.0 |
| **AI & Speech** | LangGraph 0.4.8, `google-genai` 1.75.0 (`gemini-2.5-flash`), `langchain-groq` 0.3.8 (`openai/gpt-oss-120b` / `20b`), Groq Whisper (`whisper-large-v3-turbo`), Web Speech API |
| **Auth & Security** | PyJWT 2.10.1 (HS256), Argon2id (`argon2-cffi` 23.1.0), per-IP/user rate limiters |
| **Database & Context** | PostgreSQL (Neon serverless in prod, Postgres 16 Alpine in Docker/CI), Open-Meteo API |
| **Testing & Hosting** | Pytest 8.3, Vitest 2.1, ESLint 9.17, Playwright 1.49, GitHub Actions, Vercel, Render, Neon |

---

## MCP Integration

- **Public Endpoint:** `https://twiggy-genie-xq4l.onrender.com/mcp`
- **Transport:** Streamable HTTP (`stateless_http=True`, `json_response=True`, no redirect)
- **Authentication:** `Authorization: Bearer <token>` (from `POST /api/eval/token` or `POST /api/auth/login`)

### Evaluator Token Acquisition

```bash
curl -s -X POST https://twiggy-genie-xq4l.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

### Mandatory Tools (8)

| Tool | Arguments | Purpose |
|---|---|---|
| `search_restaurants` | `city?`, `query?`, `cuisine?`, `diet?`, `max_price?`, `max_spice?`, `min_rating?`, `max_eta?`, `price_band?`, `only_open=true`, `limit=5`, `offset=0` | Search open restaurants and eligible dishes under user constraints |
| `get_menu` | `restaurant_id`, `max_price?`, `max_spice?`, `query?`, `eligible_only=true` | Retrieve menu dishes with IDs, prices, allergens, and eligibility |
| `add_to_cart` | `dish_id`, `quantity=1`, `replace_cart=false`, `restaurant_id?` | Add an eligible dish; enforces single-restaurant and safety rules |
| `view_cart` | *(none)* | Return authenticated user's cart items, subtotal, and budget status |
| `preview_order` | `delivery_address?`, `max_budget?` | Validate cart, compute ETA, and issue `confirmation_id` |
| `place_order` | `confirmation_id`, `confirm_high_value=false`, `high_value_challenge_token?`, `delivery_address?` | Consume confirmation atomically, create order, and clear cart |
| `track_order` | `order_id` | Return simulated order status and persisted status events |
| `cancel_order` | `order_id` | Cancel order if in `PLACED` or `ACCEPTED` stage |

### Multi-Turn Extension Tools (4)

| Tool | Arguments | Purpose |
|---|---|---|
| `update_cart_item` | `dish_id`, `quantity` (`1–20`) | Adjust item quantity and invalidate stale confirmations |
| `remove_cart_item` | `dish_id` | Remove a dish from the cart |
| `clear_cart` | *(none)* | Clear the active cart and invalidate pending confirmations |
| `confirm_high_value_order` | `confirmation_id`, `challenge_token` | Complete server-issued challenge for orders above ₹2,000 |

### Official Python MCP SDK Example

```python
import asyncio
import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client

TOKEN = "<your-bearer-token>"
MCP_URL = "https://twiggy-genie-xq4l.onrender.com/mcp"

async def main():
    async with streamablehttp_client(MCP_URL, headers={"Authorization": f"Bearer {TOKEN}"}) as (r, w, _):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = await session.list_tools()
            print([t.name for t in tools.tools])
            res = await session.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 3})
            print(res.structuredContent)

asyncio.run(main())
```

### MCP Inspector
1. Acquire a token from `POST /api/eval/token` (above).
2. Run `npx @modelcontextprotocol/inspector` (on Windows PowerShell: `npx.cmd @modelcontextprotocol/inspector`).
3. Select **Streamable HTTP**, set URL to `https://twiggy-genie-xq4l.onrender.com/mcp`, and add header `Authorization: Bearer <your-bearer-token>`.

---

## Local Development

### 1. Prerequisites
- Docker & Docker Compose
- Node.js 22+ (for local frontend development)

### 2. Clone & Configure Environment
```bash
git clone https://github.com/Yogendra-A/Twiggy-Genie.git
cd Twiggy-Genie
cp .env.example .env
```
*(Windows PowerShell: `Copy-Item .env.example .env`)*

Edit `.env` to provide your `GEMINI_API_KEY`, `GROQ_API_KEY`, and a 32+ character `JWT_SECRET_KEY`. Never commit `.env`.

### 3. Competition Dataset
The repository includes `1797832421911-twiggy_genie_v1/twiggy_genie_v1/` (`restaurants.json`, `dishes.json`, `intents.json`) unmodified for competition seeding and evaluation. Its `README.md` directs seeding the Twiggy Commerce API and preserving original IDs (`R001`–`R120`, `D0001`–`D3000`), with no separate public redistribution license; raw `.zip` archives remain excluded via `.gitignore`.

### 4. Start PostgreSQL & Backend (Docker Compose)
```bash
docker compose up -d --build
```
Migrations (`alembic upgrade head`) run automatically on backend startup.

### 5. Seed the Dataset (Idempotent)
```bash
docker compose exec backend python -m app.db.seed
```
Expected first-run output: `120` restaurants inserted, `3,000` dishes inserted (`0` rejected). Re-running skips all existing records cleanly.

### 6. Start the Frontend
```bash
cd frontend
npm install      # Windows PowerShell: npm.cmd install
npm run dev      # Windows PowerShell: npm.cmd run dev
```

### 7. Local URLs
- **Frontend:** `http://localhost:5173`
- **Backend API & Docs:** `http://localhost:8000/docs`
- **Health / Readiness:** `http://localhost:8000/health`, `http://localhost:8000/ready`
- **MCP Endpoint:** `http://localhost:8000/mcp`

---

## Reviewer Quick Start

1. Open https://twiggy-genie-one-sand.vercel.app in an incognito browser.
2. Click **Create account** (`/register`), enter a name, email, password, city (e.g., `Bengaluru`), delivery address, diet (`veg`, `eggetarian`, `jain`, `nonveg`), allergens, and default budget.
3. In the Genie workspace (`/app`), try a natural-language or Hinglish request (e.g., `"Find spicy veg food under 300"` or `"Kuch spicy veg khana chahiye 300 ke andar"`), or browse `/explore`.
4. Add a dish or ask Genie to add it, click **Review order** (or ask Genie to preview), inspect the confirmation card, and click **Confirm order**.
5. Open `/orders` or the order detail view to watch live simulated SSE status updates (`PLACED` → `ACCEPTED` → `PREPARING` → `OUT_FOR_DELIVERY` → `DELIVERED`).
6. To test `/mcp` externally, fetch a fresh isolated token from `POST https://twiggy-genie-xq4l.onrender.com/api/eval/token` and connect via the Python MCP SDK or MCP Inspector.

---

## Testing and Evaluation

### Deterministic & Integration Verification (Latest Verified — Dec 26, 2026)
- **Backend Deterministic Suite (`pytest -q -k "not test_live_gemini_and_groq_smoke"`):** `45 passed, 1 deselected` against a fresh PostgreSQL container (`alembic upgrade head` `0001`–`0005` + `120` restaurants / `3,000` dishes seeded with `0` rejected).
- **Frontend Checks:** `npm.cmd test` (`2/2` Vitest tests passed), `npm.cmd run lint` (`0` errors), `npx.cmd tsc --noEmit` (`0` errors), `npm.cmd run build` (TypeScript + Vite build passed).
- **Playwright Deterministic E2E:** `2/3` passed (`registration, profile update, explore, menu, cart, order SSE, and cancellation` and `bonus group ordering with two separate browser contexts`); `chat SSE streaming, tool traces, high-value confirmation, stale preview, and expired auth` timed out waiting for mocked SSE text after `page.reload()`.
- **GitHub Actions CI:** Both `Backend Migrations, Seeding & Deterministic Tests` and `Frontend Unit Tests, Lint, TypeCheck & Build` passed on `main` (`bcdef83`).
- **Production Smoke & MCP Verification (`https://twiggy-genie-xq4l.onrender.com`):** Verified `120` restaurants / `3,000` dishes, registration/login, discovery, cart updates, explicit & >₹2,000 high-value confirmation, order tracking, contextual recommendations, group ordering, Groq Whisper transcription, live AI chat SSE + Hinglish, and official Python MCP SDK (`401` unauthenticated, `12` tools including all `8` mandatory tools).

### Live-Model Evaluation Results (40 Competition Intents & Adversarial Suite)

> **Note:** Deterministic unit/integration tests verify code paths and safety enforcement, not live LLM task completion. Earlier baseline/partial runs were throttled by free-tier Gemini (`20` RPD) and Groq (`8,000` TPM / `100` RPD) limits; the final submission runs against production (`https://twiggy-genie-xq4l.onrender.com`) completed all `40/40` original intents and `10/10` adversarial cases with `0` infrastructure errors and `0` constraint violations.

| Run | Scope | Passed | Violations | Infra Errors | Report |
|---|---|---:|---:|---:|---|
| **Final Submission (`final_submission`)** | **40 original intents (prod)** | **`35 / 40` (`87.5%`)** | **`0` (`0.0%`)** | **`0`** | [eval/results/final_submission.md](eval/results/final_submission.md) |
| **Adversarial Submission (`adversarial_submission`)** | **10 adversarial cases (prod)** | **`9 / 10` (`90.0%`)** | **`0` (`0.0%`)** | **`0`** | [eval/results/adversarial_submission.md](eval/results/adversarial_submission.md) |
| Baseline (`baseline`) | 40 original intents (historical) | `7 / 40` (`17.5%`) | `0` (`0.0%`) | `33` (`429` rate limits) | [eval/results/baseline.md](eval/results/baseline.md) |
| Phase 8 Final (`final`) | 40 original intents (historical) | `15 / 40` (`37.5%`) | `0` (`0.0%`) | `21` (`429` rate limits) | [eval/results/final.md](eval/results/final.md) |
| Phase 8B Partial (`final_8b`) | Resumable run (historical) | `2 / 4` (`50.0%`) | `0` (`0.0%`) | `1` (`429` rate limit) | [eval/results/final_8b.md](eval/results/final_8b.md) |
| Adversarial (`adversarial`) | 10 adversarial cases (historical) | `8 / 10` (`80.0%`) | `0` (`0.0%`) | `2` (`429` rate limits) | [eval/results/adversarial.md](eval/results/adversarial.md) |

- **Final Submission (`final_submission`) Telemetry:** `40/40` attempted and completed; `35` passed (`87.5%`), `5` failed (`task_failure`), `0` infra errors, `0` constraint violations; avg `5.78` MCP tool calls/case; latency avg `54,524.33 ms`, median `45,347.62 ms`, P95 `117,078.42 ms`; `321` LLM calls (`105` Gemini `gemini-2.5-flash` turns, `3` deterministic `none` turns, `0.0%` fallback); `1,138,474` input / `18,194` output tokens; estimated cost `$0.387027` (`partial`).
- **Adversarial Submission (`adversarial_submission`) Telemetry:** `10/10` attempted and completed; `9` passed (`90.0%`), `1` failed (`task_failure`), `0` infra errors, `0` constraint violations; avg `7.3` MCP tool calls/case; latency avg `64,980.98 ms`, median `54,743.55 ms`, P95 `171,473.65 ms`; `99` LLM calls (`33` Gemini `gemini-2.5-flash` turns, `0.0%` fallback); `340,453` input / `5,769` output tokens; estimated cost `$0.116558` (`estimated`).

*(Dataset note: Intent #6 requests `"Spice House 7"`, which is absent from `restaurants.json`; `R007` is `"Dosa Junction 7"`. No match is fabricated.)*

### Reproduction Commands
```bash
# Deterministic backend tests (inside Docker)
docker compose exec backend pytest -q -k "not test_live_gemini_and_groq_smoke"

# Resumable live evaluation against local or deployed backend
python -m eval.run_eval --base-url http://127.0.0.1:8000 --suite original --output-tag final_eval --delay-seconds 3.0
python -m eval.run_eval --base-url http://127.0.0.1:8000 --suite adversarial --output-tag adversarial --delay-seconds 10.0
```

---

## Engineering Decisions

1. **Shared Commerce Service Layer:** REST routes and MCP tools both call the same `catalog_service`, `cart_service`, `order_service`, and `group_service` functions, eliminating business-logic drift between the web UI and external MCP clients.
2. **Deterministic Backend Guardrails:** Dietary, allergen, budget, and confirmation policies are enforced in Python + PostgreSQL transactions rather than system prompts, preventing prompt injections or malformed model arguments from bypassing safety rules.
3. **PostgreSQL-Backed Order State:** Simulated order progression is derived from `orders.created_at` elapsed time and persisted with a unique `(order_id, status)` constraint, ensuring status tracking survives Render container restarts without duplicate events.
4. **Native Gemini SDK Adapter:** Replaced `langchain-google-genai`'s tool-call wrapper with a native `google-genai` adapter (`_NativeGeminiChatModel`) to preserve provider-returned `thought_signature` parts verbatim across multi-turn tool calls without disabling validation.
5. **Fetch-Based SSE Streaming:** Used Server-Sent Events (`/api/chat/conversations/{id}/messages`, `/api/orders/{id}/events`, `/api/groups/{id}/events`) with `Authorization` headers over `fetch` instead of `EventSource`, avoiding bearer tokens in URLs.

---

## Deployment and Limitations

- **Hosting Stack:** Vercel (frontend SPA), Render Free Tier (Docker backend + `/mcp`), and Neon (serverless PostgreSQL). See [DEPLOYMENT.md](DEPLOYMENT.md) for setup and troubleshooting.
- **Render Cold Starts:** The Render free tier spins down after 15 minutes of inactivity, causing a ~50–60s delay on the first request after idle.
- **Provider Quotas:** Free-tier Gemini (`20` RPD) and Groq (`8,000` TPM / `100` RPD) limits throttle sustained multi-turn evaluations until higher/paid quota is configured.
- **Simulated Commerce & ETA:** Delivery ETAs use Haversine distance with city-center fallback coordinates and dish `prep_minutes`, not live road routing; `is_open` comes from the static dataset.
- **Browser Speech Support:** Microphone capture (`MediaRecorder`) requires HTTPS and user permission; `window.speechSynthesis` availability varies by browser/OS.
- **Dataset Redistribution:** The competition dataset is included solely for seeding and evaluation per competition instructions without a separate redistribution license.

---

## AI Assistance

This project was developed with AI engineering assistance (Antigravity AI coding agent) under human architectural direction, code review, and automated/live verification. Full disclosures and per-phase verification logs are maintained in [AI_USAGE.md](AI_USAGE.md).

---

## Author

**Yogendra A**  
GitHub: https://github.com/Yogendra-A
