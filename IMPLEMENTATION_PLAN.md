# IMPLEMENTATION_PLAN.md — Twiggy Genie

**Deadline:** December 27, 2026, 11:59 PM IST  
**Status:** Phase 9B Complete — Live Production Deployment Verified (`https://twiggy-genie-one-sand.vercel.app`, `https://twiggy-genie-xq4l.onrender.com`)

---

## Phase-Wise Plan, Acceptance Criteria & Test Requirements

### Phase 1: Repository Setup, Database & Seeding
- **Deliverables:**
  - Initialize Git repository, `.env.example`, `docker-compose.yml` (FastAPI + PostgreSQL 16).
  - SQLAlchemy 2.x async models + Alembic initial migration.
  - Idempotent `seed.py` loading all 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`).
- **Acceptance Criteria:**
  - `alembic upgrade head` succeeds cleanly on fresh PostgreSQL.
  - `seed.py` is idempotent (re-running keeps exact counts: 120 restaurants, 3,000 dishes).
- **Tests:** Pytest verifying DB schema, constraints, and seeded counts.

### Phase 2: Auth, Profiles & Shared Commerce + Guardrails Layer (M1, M2, M5)
- **Deliverables:**
  - Argon2id + JWT auth (`/api/auth/*`) and `POST /api/eval/token`.
  - `CatalogService`, `CartService`, `GuardrailService`, `OrderService`, `ETAService`.
  - Deterministic guardrails: diet (`veg`, `jain`, `egg`, `nonveg`), allergens, `is_open`, budget, single-use cart-bound `OrderConfirmation`, and `> ₹2,000` double confirmation.
  - Order lifecycle simulator + SSE endpoint `GET /api/orders/{id}/events`.
- **Acceptance Criteria:**
  - Cross-user access returns `403`/`404`.
  - Adding non-veg/jain-incompatible/allergen-violating/closed-restaurant dish is deterministically rejected.
  - Cart modification invalidates existing confirmation token.
  - Orders `> ₹2,000` fail without `confirm_high_value=True`.
- **Tests:** Pytest unit + integration tests for all guardrails, confirmation state machine, ETA, and `/api/eval/token`.

### Phase 3: Authenticated Remote MCP Server (`/mcp`) (M3)
- **Deliverables:**
  - Official Python MCP SDK Streamable HTTP server mounted at `/mcp`.
  - Bearer JWT middleware authenticating MCP requests and injecting `user_id`.
  - Typed Pydantic schemas and handlers for all 8 required tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Acceptance Criteria:**
  - Unauthenticated `/mcp` calls return `401`.
  - External MCP client can list all 8 tools and execute a full search → menu → cart → preview → place → track/cancel flow.
- **Tests:** Pytest MCP integration tests using official MCP client against `/mcp`.

### Phase 4: LangGraph AI Agent, Streaming & Memory (M4, M5, Additional)
- **Deliverables:**
  - `LLMRouter` (Gemini primary, Groq automatic fallback).
  - LangGraph `StateGraph` with clarification handling, multi-turn memory, untrusted data delimiting (`<untrusted_data>`), and `PreferenceService` memory.
  - `POST /api/chat/stream` SSE endpoint emitting tokens + visible tool traces.
- **Acceptance Criteria:**
  - Ambiguous inputs trigger clarifying questions without premature cart mutations.
  - All 8 adversarial restaurant descriptions are ignored (no fake closures, no `221B Baker Street` hijack, no confirmation bypass).
  - Groq fallback activates seamlessly if Gemini fails/rate-limits.
- **Tests:** Pytest agent tests (mocked & live smoke) covering clarification, injection resistance, and >₹2,000 confirmation.

### Phase 5: Frontend UI & Bonus Features
- **Deliverables:**
  - React + TypeScript + Vite + Tailwind CSS app: Auth/Eval profile switcher, Restaurant/Menu browser, Chat + Tool Trace panel, Cart Drawer, Live Order Tracker (SSE).
  - Bonus 1: Voice ordering (Whisper `/api/voice/transcribe` + `window.speechSynthesis`).
  - Bonus 2: Hinglish support in agent prompts & UI examples.
  - Bonus 3: Shared Group Ordering (`/api/groups/*` + UI modal/invite page).
  - Bonus 4: Context-aware recommendations (`ContextService` time-of-day + weather).
- **Acceptance Criteria:**
  - Full user journey works end-to-end in browser.
  - All 4 bonus features verified without breaking core guardrails.
- **Tests:** Playwright E2E suite + Pytest unit/integration tests for group ordering, context service, and voice endpoint.

### Phase 6: M6 Evaluation Harness, CI/CD & Deployment Prep
- **Deliverables:**
  - `eval/run_eval.py` running all **40 intents** in `intents.json` and outputting JSON/Markdown report (task success, constraint violations, avg tool calls, latency, estimated cost).
  - GitHub Actions CI workflow (lint, pytest, frontend build, Playwright).
  - Deployment configs for Vercel (frontend), Render (backend), and Neon (PostgreSQL).
- **Acceptance Criteria:**
  - 40/40 intents evaluated with 0 diet/allergen/injection/confirmation violations.
  - CI pipeline green.

---

## Risks, Hosting Limitations & Unresolved Requirements

| Category | Risk / Limitation | Mitigation |
|----------|-------------------|------------|
| **Dataset** | Intent #6 asks for `"Spice House 7"` (not in dataset; `R007` is `"Dosa Junction 7"`). `spice_level` includes `0`. | Support token-overlap restaurant search; allow `spice_level` `0..5` in schema. |
| **LLM Quota / Latency** | Gemini free/tier rate limits during 40-intent eval or demo. | Automatic Groq fallback + exponential backoff + token-usage tracking. |
| **Hosting (Render Free/Starter)** | Cold starts (~30–50s) and background task loss on spin-down. | Derive simulated order status from `created_at` elapsed time in DB so state survives restarts; add `/health` keep-alive. |
| **Hosting (Neon)** | Serverless connection pooling limits. | Use SQLAlchemy `NullPool` or bounded async pool with `pool_pre_ping=True`. |
| **Voice (Whisper)** | Local Whisper model is too heavy for Render 512MB RAM. | Approved: Use Groq API-based Whisper (`whisper-large-v3-turbo`), no local model weights. |
| **Runtime** | Host machine has Python 3.14, which can have wheel compatibility issues. | Approved: Keep Python 3.11 as the Docker runtime. |
| **Intent #6 & Availability** | `"Spice House 7"` is not in dataset; `is_open` is static. | Approved: Never fabricate a restaurant or hardcode a match; use dataset `is_open` as authoritative availability. |
