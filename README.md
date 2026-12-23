# Twiggy Genie

Production-oriented AI food ordering application (India AI Open Round 2 — AI Engineer Build).

## Current Status

- **Phase 0:** Discovery & Architecture Freeze (Complete)
- **Phase 1:** Backend foundation, PostgreSQL schema & migrations, Argon2id + JWT authentication, `/api/eval/token`, health/readiness endpoints, and idempotent dataset seeding (Complete)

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

## Dataset Note

The `1797832421911-twiggy_genie_v1/` directory contains the competition-supplied dataset (`India AI Open, Round 2`) preserved without modification for seeding and evaluation.
