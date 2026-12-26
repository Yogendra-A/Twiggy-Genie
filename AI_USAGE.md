# AI Usage & Engineering Log — Twiggy Genie

This document tracks AI-assisted engineering activities, verification steps, and human/engineer oversight for **Twiggy Genie** (India AI Open Round 2).

## Model & Tooling Disclosure

- **Primary Coding Assistant:** Antigravity AI coding agent
- **Target Runtime LLMs (Application):**
  - Primary: Google Gemini (`gemini-2.5-flash` / `gemini-2.5-pro` via `google-genai` or LangChain Google GenAI)
  - Fallback: Groq (Llama 3.3 70B / Mixtral via `langchain-groq`)
  - Speech-to-Text: Groq API-based Whisper (`whisper-large-v3-turbo`)
  - Text-to-Speech: Browser Web Speech API (`window.speechSynthesis`)

## Dataset Redistribution Note

- The `1797832421911-twiggy_genie_v1/` directory contains the competition-supplied dataset (`India AI Open, Round 2`). Its `README.md` specifies seeding the Twiggy Commerce API and preserving IDs for automated evaluation, without a separate open-source redistribution license. The raw `.zip` archive is excluded via `.gitignore`, while the extracted JSON/CSV files are kept unmodified in the repository solely for competition seeding and evaluation.

## Phase 0: Discovery & Architecture Freeze

- **Activities Performed:**
  - Inspected workspace directory (`E:\Projects\Twiggy Genie`) and verified Git initialization status (not yet initialized).
  - Inspected competition dataset archive (`1797832421911-twiggy_genie_v1.zip`) and extracted files (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`).
  - Verified exact record counts (120 restaurants, 3,000 dishes, 40 evaluation intents), schema types, foreign-key integrity, and CSV/JSON parity using read-only Python inspection scripts.
  - Identified dataset anomalies (`spice_level: 0` on 430 dishes vs README `1-5`, `price_band` `1-3` vs README `1-4`, Intent #6 referencing non-existent `"Spice House 7"` while `R007` is `"Dosa Junction 7"`).
  - Cataloged all 8 adversarial restaurant descriptions containing 3 distinct prompt-injection payloads (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
  - Authored `MASTER_SPEC.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`, `AI_USAGE.md`, and `.gitignore`.
- **Verification:**
  - All dataset counts, field types, and anomalies were verified directly via Python scripts against the read-only dataset files.
  - No application code was written, no dependencies were installed, and no original dataset files were modified.

## Phase 1–N Log (To Be Updated Per Phase)

| Phase | Date | Scope | AI Assistance | Human/Automated Verification |
|-------|------|-------|---------------|------------------------------|
| Phase 0 | 2026-12-23 | Discovery & Architecture Freeze | Dataset inspection, schema design, planning docs | Verified against raw JSON/CSV files |
| Phase 1 | 2026-12-23 | Backend Foundation, Auth, DB & Seeding | FastAPI app, SQLAlchemy 2.x models, Alembic migration, Argon2id/JWT auth, `/api/eval/token`, idempotent `seed.py`, Docker Compose, Pytest suite | Verified via Docker Compose, Alembic `upgrade head`, idempotent seeding (120/3,000), and Pytest against PostgreSQL |
| Phase 2 | 2026-12-23 | Commerce Services, Guardrails, Carts & Order Lifecycle | `catalog_service`, `cart_service`, `order_service`, `eta.py`, `guardrails.py`, Alembic `0002`, REST routers, 10 new PostgreSQL tests | Verified on fresh disposable DB (`0001`->`0002`), idempotent seeding, 21/21 Pytest pass, and live API checks |
| Phase 3 | 2026-12-23 | Guardrail Hardening, Budget Policy, High-Value Challenge & Trust Boundaries | Allergen alias normalization, fail-safe metadata checks, `explicit_max_budget`, `high_value_challenge_token` + `/confirm-high-value`, `Cart -> OrderConfirmation -> Order` lock order, `build_safe_llm_restaurant_view`, evaluator city-only address, 9 adversarial test suites | Verified on fresh disposable DB (`0001`->`0003`), idempotent seeding, 30/30 Pytest pass, and live API checks |
| Phase 4 | 2026-12-23 | Authenticated Remote MCP Server (`/mcp`) | `mcp==1.26.0` `FastMCP` (`stateless_http=True`), `MCPAuthMiddleware` (`ContextVar` user isolation), 8 mandatory tools + 4 multi-turn extensions, protocol-level integration tests | Verified on fresh disposable DB (34/34 Pytest pass) and live external MCP SDK client over `/mcp` |
| Phase 5 | 2026-12-23 | LangGraph Agent, Gemini/Groq Router, Persistence, Memory & SSE | `LLMRouter` (`gemini-2.5-flash` + `openai/gpt-oss-120b`), `InternalMCPClient`, `StateGraph` confirmation state machine, `Conversation`/`ConversationMessage`/`UserPreference` (Alembic `0004`), `/api/chat/*` SSE, instrumentation | Verified on fresh disposable DB (`0001`->`0004`, 39/39 Pytest pass) including deterministic mocked-model suites and live Gemini + Groq smoke tests |
| Phase 6 | 2026-12-23 | Genie Web Frontend, Live Order Tracking SSE & Preference Fix | React + TypeScript + Vite + Tailwind app (`frontend/`), fetch-based SSE reader, collapsible MCP tool traces, live cart, 2-stage >₹2,000 confirmation UI, `GET /api/orders/{order_id}/events` SSE, `DELIVERED`-only preference memory fix, Vitest + Playwright E2E + visual screenshots | Verified via fresh disposable DB backend suite, Vitest, ESLint, `tsc -b` + `vite build`, Playwright E2E (including live-model browser conversation), and 1440px/768px/390px visual inspection |
| Phase 7 | 2026-12-24 | Bonus A-D: Voice, Hinglish, Group Orders & Contextual Recommendations | Groq Whisper `/api/voice/transcribe` + MediaRecorder/SpeechSynthesis, Hinglish agent & ambiguity guards + `preferred_language` (Alembic `0005`), Group Ordering (`group_orders*`, SSE `/api/groups/{id}/events`, host checkout), Open-Meteo + IST `context_service`, Playwright & Pytest suites | Verified via fresh disposable DB (`0001`->`0005`, 44/44 Pytest pass, 0 warnings), live Groq Whisper, live Open-Meteo, live Hinglish LLM, Vitest, ESLint (0 errors, 0 warnings), `tsc -b` + `vite build`, and 5/5 Playwright E2E tests |
| Phase 8 | 2026-12-24 | Evaluation Harness, Adversarial Suite, Provider Diagnostics & Deployment Prep | `eval/` harness (`run_eval.py`, `intent_loader.py`, `conversation_driver.py`, `assertions.py`, `metrics.py`, `report.py`, `adversarial_cases.json`), Gemini `thought_signature` reproducer & `LLMRouter` circuit-breaker + `429` backoff, MCP `limit=5` token reduction, Docker/deployment inspection | Executed 40-intent baseline (`7/40`, 0 violations), 10-case adversarial (`8/10`, 0 violations), and 40-intent final (`15/40`, 0 violations, 21 Groq 429s); verified fresh DB (44/44 Pytest), Vitest (2/2), ESLint (0/0), build, Playwright (5/5), and secret scans |
| Phase 8B | 2026-12-24 | Native Gemini Adapter, Quota-Aware Routing & Eval Hardening | Native `google-genai==1.75.0` adapter preserving `thought_signature`, `LLMRouter` daily-quota cooldowns, compact context & `"dessert"` catalog search expansion, `ChatTurnResponse.tool_trace` fix, resumable `eval/run_eval.py`, 2 new backend regression tests | Verified native 3-turn `gemini-2.5-flash` ordering (`TG-4CA6AC7D`), `final_8b` safe quota-stop (`2/4`, 0 violations), 45/45 deterministic backend tests on fresh DB, Vitest (2/2), ESLint (0/0), build, Playwright, and secret scans |
| Phase 9 | 2026-12-24 | Production Deployment Prep, Docker Optimization, Security & CI | Multi-stage `backend/Dockerfile` + `.dockerignore`, `render.yaml`, `frontend/vercel.json`, `.github/workflows/ci.yml`, `DEPLOYMENT.md`, production `JWT_SECRET_KEY`/`CORS_ORIGINS` validation, `postgresql+asyncpg` SSL normalization, `chat_rate_limiter`, bounded DB pool | Verified production Docker build & image size, fresh DB migrations + seeding + 45 deterministic backend tests, Vitest (2/2), ESLint (0/0), Vite build, and secret scans |
| Phase 9B | 2026-12-24 | Live Production Deployment, Seeding & Integration Verification | Trailing-slash normalization (`API_BASE`, `CORS_ORIGINS`), `PORT`-aware `mcp_internal_url`, `FastMCP` `TransportSecuritySettings` for `RENDER_EXTERNAL_HOSTNAME`, Neon `channel_binding` removal, production docs | Verified Neon seeding (120 restaurants, 3,000 dishes + idempotency), public `/mcp` 12-tool workflow + replay/isolation checks, live Gemini/Groq/Whisper, Playwright production checks, and 45/45 deterministic backend tests |
| Final Submission | 2026-12-26 | Final Live Evaluation, Production Smoke Tests, Regression & Doc Polish | Executed 40-intent (`final_submission`) and 10-case adversarial (`adversarial_submission`) live evaluations against production, production smoke tests + MCP SDK check, deterministic backend/frontend regression checks, README/AI_USAGE updates | Verified 35/40 (87.5%, 0 violations, 0 infra errors), 9/10 adversarial (90.0%, 0 violations, 0 infra errors), 45/45 deterministic backend tests, Vitest 2/2, ESLint 0 errors, tsc/Vite build, 12/12 MCP tools, and 0 secrets in tracked files or git history |
