# secunda-test — Async payment-processing microservice

Test assessment: a REST API accepts payment requests, processes them
**asynchronously** through an emulated payment gateway (2–5 s delay, ~90 %
success / ~10 % failure) in a single RabbitMQ consumer, and notifies the client
of the result via a **webhook**. Reliability is provided by the **Outbox
pattern**, **idempotency keys**, **retry with exponential backoff (3 attempts)**
and a **Dead Letter Queue**.

## Architecture

```
                  POST /api/v1/payments (Idempotency-Key)
                            |
                            v
                    FastAPI (api)            SQLAlchemy async
                   ┌──────────────────────────────┐
                   │  create Payment + outbox row │───▶ PostgreSQL (payments, outbox)
                   │  in one transaction          │
                   └──────────────┬───────────────┘
                                  │ outbox relay task (polls every ~1 s)
                                  v
        RabbitMQ  exchange "payments" ──▶ queue "payments.new" (DLX configured)
                                  │
                                  v
                FastStream consumer (single handler)
                  1. load payment, skip if already handled (idempotent)
                  2. emulate gateway (2-5 s, ~90/10) → update status + processed_at
                  3. POST webhook to webhook_url
                  4. on failure → retry (3 attempts, exp. backoff)
                                  │
              3 failed attempts    v
        exchange "payments.dlx" ──▶ queue "payments.dead" (DLQ, logged by monitor)
```

## Tech stack

- Python **>= 3.14** (managed by `uv`)
- FastAPI + Pydantic v2, SQLAlchemy 2.0 (async) + asyncpg, PostgreSQL
- RabbitMQ via **FastStream**, Alembic migrations
- Docker + docker-compose

## Quick start (Docker)

```bash
docker compose up --build
```

This boots `db` (PostgreSQL), `rabbitmq`, runs the `migrate` step, then starts
`api` (http://localhost:8000) and `consumer`. Endpoints:

| Service  | URL                                    |
|----------|----------------------------------------|
| API      | http://localhost:8000                  |
| API docs | http://localhost:8000/docs             |
| RabbitMQ | http://localhost:15672 (guest/guest)   |

Teardown (wipes the DB and queues):

```bash
docker compose down -v
```

## API usage

All endpoints require the static API key in the `X-API-Key` header
(default `change-me`, override via `API_KEY`).

**Create a payment** — `Idempotency-Key` header is required. Returns `202`.

```bash
curl -X POST http://localhost:8000/api/v1/payments \
  -H "X-API-Key: change-me" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{
    "amount": "100.00",
    "currency": "RUB",
    "description": "Order #123",
    "metadata": {"customer_id": 42},
    "webhook_url": "http://host.docker.internal:8001/hook"
  }'
```

Response: `{"payment_id": "...", "status": "pending", "created_at": "..."}`.

Repeating the same `Idempotency-Key` returns the same `payment_id` (no new row).

**Get a payment**

```bash
curl http://localhost:8000/api/v1/payments/<payment_id> \
  -H "X-API-Key: change-me"
```

Returns the full payment including `status` (`pending` / `succeeded` /
`failed`), `processed_at` and `webhook_sent_at`.

## Local development (no Docker)

Prerequisites: PostgreSQL and RabbitMQ reachable at the DSNs in `.env` /
environment (defaults assume `localhost:5432` and `localhost:5672`).

```bash
uv sync
uv run alembic upgrade head      # apply migrations
uv run test-a                    # API on http://localhost:8000
uv run test-a-consumer           # FastStream consumer
```

## Configuration

Copy `.env.example` to `.env` and adjust if needed. All variables have
sane defaults and can be set via environment variables.

| Variable                 | Default                                      | Purpose                                  |
|--------------------------|----------------------------------------------|------------------------------------------|
| `DATABASE_URL`           | `postgresql+asyncpg://pay:pay@localhost:5432/payments` | DB DSN                    |
| `RABBITMQ_URL`           | `amqp://guest:guest@localhost:5672/`         | RabbitMQ DSN                             |
| `API_KEY`                | `change-me`                                  | static key for `X-API-Key`               |
| `OUTBOX_POLL_INTERVAL`   | `1.0`                                        | outbox relay poll period (s)             |
| `OUTBOX_BATCH_SIZE`      | `50`                                         | outbox relay batch size                  |
| `ENABLE_OUTBOX_RELAY`    | `true`                                       | run the relay task in the API process    |
| `GATEWAY_MIN_DELAY`      | `2.0`                                        | gateway delay range (s)                  |
| `GATEWAY_MAX_DELAY`      | `5.0`                                        | gateway delay range (s)                  |
| `GATEWAY_SUCCESS_RATE`   | `0.9`                                        | gateway success probability (0..1)       |
| `RETRY_ATTEMPTS`         | `3`                                          | consumer retry count                     |
| `RETRY_BASE_DELAY`       | `1.0`                                        | first retry delay (s)                    |
| `RETRY_BACKOFF_FACTOR`   | `2.0`                                        | backoff multiplier                       |
| `WEBHOOK_TIMEOUT`        | `10.0`                                       | webhook HTTP timeout (s)                 |

## Reliability

- **Outbox pattern** — `Payment` and its `payment.created` event are written in
  one transaction; the relay publishes the event to RabbitMQ and then marks it
  published. No event is lost if the broker is temporarily down.
- **Idempotency keys** — a unique `idempotency_key` per payment; duplicate
  `POST` calls return the existing payment.
- **At-least-once delivery + idempotent consumer** — redeliveries are safe: the
  consumer skips gateway processing if `status != pending` and skips the
  webhook if `webhook_sent_at` is set.
- **Retry** — the consumer handler is wrapped in `retry_async`
  (3 attempts, exponential backoff 1 s → 2 s → 4 s).
- **DLQ** — queue `payments.new` declares a dead-letter exchange; after 3 failed
  attempts the message is rejected and lands in `payments.dead`, where the
  monitor logs it.

## Observing the DLQ

Watch consumer logs for `message dead-lettered`, or inspect the queue
`payments.dead` in the RabbitMQ management UI (http://localhost:15672).

## Testing & lint

Tests need a reachable PostgreSQL with the schema applied and credentials
matching `DATABASE_URL` (default `pay:pay@localhost:5432/payments` — the
`db` service from `docker compose up -d db`). If port 5432 is already taken on
your host, start the DB on another port and point `DATABASE_URL` at it:

```bash
docker run -d --name pg-test -p 15432:5432 \
  -e POSTGRES_USER=pay -e POSTGRES_PASSWORD=pay -e POSTGRES_DB=payments \
  postgres:16-alpine
DATABASE_URL=postgresql+asyncpg://pay:pay@localhost:15432/payments \
  uv run alembic upgrade head

uv run pytest
uv run ruff check src tests
uv run ty check src tests
```

## Project layout

```
alembic/            migrations (payments + outbox)
docker-compose.yml  full stack: db, rabbitmq, migrate, api, consumer
entrypoint.sh       waits for db + rabbitmq before starting a service
src/test_a/
  bootstrap.py      composition root: wires use cases + adapters
  domain/           business rules (no framework imports)
    enums.py        Currency, PaymentStatus
    entities.py     Payment, OutboxRow
    events.py       PaymentCreatedEvent (outbox/queue contract)
    ports.py        protocols: repositories, UnitOfWork, gateway, webhook, clock
  application/      use cases: create/get payment, process, outbox relay
  core/             settings (pydantic-settings), retry_async
  infrastructure/   adapters
    api/            FastAPI app, routes, Pydantic schemas, X-API-Key security
    persistence/    async engine/session, models, repositories + UnitOfWork
    messaging/      RabbitMQ topology, publisher, FastStream consumer
    services/       emulated gateway, webhook sender, clock, outbox relay task
tests/              pytest suite (API + unit tests with in-memory fakes)
```

See `docs/TASK.md` for the original assessment, `docs/IMPLEMENTATION.md` for
the full design, `docs/ARCHITECTURE.md` for the layered architecture and
`docs/CHECKLIST.md` for progress.
