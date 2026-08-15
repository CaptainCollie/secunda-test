# Progress checklist

Tick items as they are completed. Detailed instructions for each item are in
[`docs/IMPLEMENTATION.md`](./IMPLEMENTATION.md).

Status legend: `[ ]` not started · `[~]` in progress · `[x]` done.

## Build steps

- [x] **Step 0 — Scaffolding & dependencies**: pyproject deps, scripts
      (`test-a`, `test-a-consumer`), `uv sync` green on Python 3.14.
- [x] **Step 1 — Models & migrations**: `payments` + `outbox` tables via
      Alembic (CHECKLIST item 1).
- [x] **Step 2 — API endpoints**: `POST` / `GET /api/v1/payments` with
      `X-API-Key` auth (item 2).
- [x] **Step 3 — Outbox pattern**: relay publishes outbox events to
      `payments.new` and sets `published_at` (item 4).
- [x] **Step 4 — Consumer**: one handler — emulate gateway, update DB, send
      webhook (item 3).
- [x] **Step 5 — Retry**: 3 attempts, exponential backoff (item 5).
- [x] **Step 6 — DLQ**: `payments.dead` via DLX + monitor (item 6).
- [x] **Step 7 — Docker**: compose with db, rabbitmq, migrate, api, consumer
      (item 7).
- [x] **Step 8 — Documentation**: README + `.env.example` (item 8).
- [x] **Step 9 — Tests & lint**: pytest API suite + retry unit tests, `ruff`
      and `ty` clean.
- [x] **Step 10 — Clean-architecture refactor**: split into
      `domain` / `application` / `infrastructure` with a `bootstrap.py`
      composition root; adapters (`api`, `persistence`, `messaging`,
      `services`) implement the ports from `domain/ports.py`; added
      `docs/ARCHITECTURE.md` and use-case unit tests in `tests/application/`
      (fakes in `tests/application/fakes.py`); updated `AGENTS.md`,
      `IMPLEMENTATION.md` layout/steps and `README.md` layout.

## Task deliverables (assessment criteria)

- [x] 1. Models and migrations: tables `payments` and `outbox`.
- [x] 2. API endpoints: create and get payment.
- [x] 3. Consumer: one handler that does everything.
- [x] 4. Outbox pattern: guaranteed event delivery.
- [x] 5. Retry: 3 attempts with exponential delay.
- [x] 6. Dead Letter Queue for finally-failed messages.
- [x] 7. Docker: compose file with postgres, rabbitmq, api, consumer.
- [x] 8. Documentation: README with launch instructions and examples.

## Verification (smoke scenario)

- [x] `docker compose up --build -d` — all services healthy.
- [x] `POST /api/v1/payments` → `202` with `payment_id`, `status`, `created_at`.
- [x] Duplicate `Idempotency-Key` → same `payment_id`, still `202`.
- [x] Consumer processes in ~2-5 s; GET shows terminal `status` + `processed_at`.
- [x] Webhook received at local echo server with the result.
- [x] Dead `webhook_url` → 3 retries with growing delays → message in `payments.dead`.
- [x] `uv run ruff check src tests`, `uv run ty check src tests` and
      `uv run pytest` pass.
