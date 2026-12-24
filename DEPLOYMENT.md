# Twiggy Genie — Production Deployment Guide

This guide describes the live **Twiggy Genie** deployment using **Neon (PostgreSQL)**, **Render (Docker Backend + `/mcp`)**, and **Vercel (Frontend)**, and how to keep it accessible through **January 31**.

### Active Public Endpoints (Verified)
- **Frontend (Vercel):** `https://twiggy-genie-one-sand.vercel.app`
- **Backend (Render):** `https://twiggy-genie-xq4l.onrender.com`
- **MCP (Streamable HTTP):** `https://twiggy-genie-xq4l.onrender.com/mcp`

---

## 1. Create the Neon PostgreSQL Database

1. Sign in to [Neon Console](https://console.neon.tech) and create a project (`little-mud-14208624`, PostgreSQL).
2. Copy the **Pooled connection string** (e.g. `postgresql://user:pass@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=verify-full`).
3. **Configuration Applied (`backend/app/config.py`):**
   - Automatically normalizes `postgresql://` / `postgres://` → `postgresql+asyncpg://`.
   - Strips unsupported `channel_binding` query parameters for `asyncpg`.
   - Converts `sslmode=...` → `ssl=...` (preserving `ssl=verify-full`), paired with `PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt` when needed.
4. **Free Tier Limits:** `100` CU-hours/month, `1 GB` storage, `5 GB` egress, scales to zero after 5 minutes of inactivity.

## 2. Configure the Render Backend (`render.yaml`)

1. Sign in to [Render Dashboard](https://dashboard.render.com) → **New +** → **Blueprint**, and connect `Yogendra-A/Twiggy-Genie`.
2. Render configuration: `plan: free`, **Root Directory:** `backend`, **Dockerfile Path:** `./Dockerfile`, `healthCheckPath: /health`.
3. **Free Tier Limits:** `512 MB` RAM, `750` free instance hours/month, spins down after `15` minutes of inactivity (~`50–60s` cold start).

## 3. Set Backend Environment Secrets in Render

Set the following secrets in Render → **Environment**:

- `ENVIRONMENT=production`
- `DATABASE_URL=<your Neon pooled URL>`
- `JWT_SECRET_KEY=<32+ char random secret; Render generateValue creates one>` (dev placeholders are rejected in production)
- `CORS_ORIGINS=["https://twiggy-genie-one-sand.vercel.app"]` (JSON array; trailing slashes are normalized in `backend/app/config.py`, and wildcard `*` is rejected in production)
- `GEMINI_API_KEY=<funded/active Gemini API key>`
- `GROQ_API_KEY=<active Groq API key for fallback & Whisper>`
- `PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt`
- `MCP_INTERNAL_URL`: Automatically defaults to `http://127.0.0.1:${PORT:-8000}/mcp` in `backend/app/config.py`, and `backend/app/mcp/server.py` configures `TransportSecuritySettings` for `RENDER_EXTERNAL_HOSTNAME` so public HTTPS `/mcp` requests are accepted without `421 Misdirected Request`.

## 4. Run Migrations and Seed the Dataset

- Migrations (`alembic upgrade head`) run automatically on container startup via [backend/Dockerfile](backend/Dockerfile).
- Because the competition dataset is not baked into the public container without redistribution clearance, run one-time idempotent seeding from your local machine targeting the Neon `DATABASE_URL` (or Render Shell):
  ```bash
  DATABASE_URL="postgresql+asyncpg://..." python -m app.db.seed
  ```
- Verify `/ready` returns `{"status":"ready","database":"connected"}` and `120` restaurants / `3,000` dishes exist.

## 5. Connect the Vercel Frontend (`frontend/vercel.json`)

1. Sign in to [Vercel](https://vercel.com) → **Add New Project** → import `Yogendra-A/Twiggy-Genie`.
2. Set **Root Directory** to `frontend`.
3. Add build-time environment variable:
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`
4. Deploy. [frontend/vercel.json](frontend/vercel.json) configures React Router SPA fallback rewrites and security headers.

## 6. Configure Allowed Origins (`CORS_ORIGINS`)

- After Vercel assigns your production URL (`https://<app>.vercel.app`), update `CORS_ORIGINS` on Render to include that exact origin (comma-separated if adding a custom domain) and redeploy/restart Render.

## 7. Test Public `/mcp` Authentication

```bash
TOKEN=$(curl -s -X POST https://<your-render-service>.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' | jq -r .token)
```
Connect with the official Python MCP SDK (`Streamable HTTP`) to `https://<your-render-service>.onrender.com/mcp` with `Authorization: Bearer $TOKEN` and verify `list_tools()` returns all 8 mandatory tools.

## 8. Verify HTTPS SSE Streaming

- Open `https://<your-vercel-domain>.vercel.app/app`, sign in, and send a message.
- Confirm progressive `text_delta`, `tool_call`, `tool_result`, and `done` events arrive in Network DevTools (`Content-Type: text/event-stream`), and place an order to verify live `/api/orders/{id}/events` progression.

## 9. Verify All Four Bonus Features

- **Voice:** Click microphone in Genie composer, record, stop & transcribe via `POST /api/voice/transcribe`, review text, send, and test **Listen**.
- **Hinglish:** Send `"Kuch spicy veg khana chahiye 300 ke andar"` and verify constraint preservation.
- **Group Ordering:** Create a group at `/groups`, copy invite link, join from an incognito window, add items, and verify live SSE sync + host checkout.
- **Context Recommendations:** Verify `/app` empty state shows local meal period, verified Open-Meteo weather (or graceful omission if unavailable), and real catalog picks.

## 10. Keep Deployment Accessible Until January 31

- **Render:** 750 free hours/month covers 1 web service 24/7 (`744` hrs/month). To avoid 60s cold starts during reviewer evaluation windows, configure an external cron/UptimeRobot ping every 10–14 minutes to `GET /health` (note: keep-alive pings consume Render free hours and do not hit Neon if `/health` is used instead of `/ready`).
- **Neon:** 100 CU-hours/month is sufficient for intermittent reviewer traffic because Neon scales to zero after 5 minutes of inactivity.
- **Provider Quotas:** Ensure `GEMINI_API_KEY` (>20 RPD free limit) and/or `GROQ_API_KEY` (Developer tier) have sufficient quota for reviewer evaluation and 40-intent runs.

## 11. Diagnosing Deployment Failures

- **`502` / Startup Failure on Render:** Check Render Logs for `SettingsError` (`JWT_SECRET_KEY` < 32 chars or placeholder in `ENVIRONMENT=production`, or `CORS_ORIGINS` containing `*`).
- **Database SSL Error:** Ensure `DATABASE_URL` includes `?ssl=require` (auto-converted from `sslmode=require`).
- **404 on Refresh in Vercel:** Verify **Root Directory** is `frontend` so `frontend/vercel.json` is active.
- **Empty Restaurant Search:** Confirm `python -m app.db.seed` was executed against the production Neon DB.
