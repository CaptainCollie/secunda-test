# Implementation Plan

Test assessment: **Asynchronous payment-processing microservice**.

This is the single source of truth. Read it fully before implementing anything.
Track progress in [`CHECKLIST.md`](./CHECKLIST.md).

---

## 1. Goal

Build a microservice that accepts payment requests over HTTP, processes them
**asynchronously** through an emulated payment gateway, and notifies the client
of the result via a **webhook**. Reliability must be guaranteed via the
**Outbox pattern**, **idempotency keys**, **retry with exponential backoff
(3 attempts)** and a **Dead Letter Queue**.

## 2. Restructured requirements

### 2.1 Entity `Payment`

| Field             | Type                          | Notes                                |
|-------------------|-------------------------------|--------------------------------------|
| `id`              | UUID (uuid4)                  | PK, generated server-side            |
| `amount`          | decimal                       | `Numeric(12, 2)`, > 0                |
| `currency`        | str (enum)                    | `RUB`, `USD`, `EUR`                  |
| `description`     | str                           | short string                         |
| `metadata`        | JSON (JSONB)                  | free-form extra info                 |
| `status`          | str (enum)                    | `pending`, `succeeded`, `failed`     |
| `idempotency_key` | str                           | unique, protects against duplicates  |
| `webhook_url`     | str                           | client notification endpoint         |
| `created_at`      | timestamptz (UTC)             |                                      |
| `processed_at`    | timestamptz (UTC), nullable   | set when the gateway finishes        |
| `webhook_sent_at` | timestamptz (UTC), nullable   | internal, required for safe retries  |

`webhook_sent_at` is an internal extension (not in the task) but **required**
so the consumer is idempotent and retries never skip a not-yet-delivered
webhook.

### 2.2 API (all endpoints behind a static `X-API-Key` header)

**POST `/api/v1/payments`**

- Required header: `Idempotency-Key`.
- Body: `amount`, `currency`, `description`, `metadata`, `webhook_url`.
- Success: `202 Accepted` → `{payment_id, status, created_at}`.
- Duplicate `Idempotency-Key` → return the same `202` with the existing
  payment (idempotent, no new row).

**GET `/api/v1/payments/{payment_id}`**

- Success: full payment info.
- Not found: `404`.

### 2.3 Async pipeline

1. `POST` creates the `Payment` (status `pending`) and an **outbox event** in
   the same DB transaction.
2. An **outbox relay** publishes the event to the RabbitMQ queue `payments.new`
   and marks the outbox row published.
3. A **single consumer**:
   - receives the message;
   - emulates gateway processing (random 2-5 s; ~90 % success / ~10 % failure);
   - updates `status` (+ `processed_at`) in the DB;
   - sends the webhook to `webhook_url`;
   - retries on send errors.

### 2.4 Reliability requirements

- Outbox pattern for guaranteed event publication.
- Idempotency keys to protect against duplicate payments.
- Retry: 3 attempts with exponential backoff.
- DLQ: messages not processed after 3 attempts land in a Dead Letter Queue.
- Static API key (`X-API-Key`) for every endpoint.

### 2.5 Mandatory tech stack

- Python **>= 3.14** (uv-managed).
- FastAPI + Pydantic **v2**.
- SQLAlchemy **2.0** (async) + PostgreSQL.
- RabbitMQ via **FastStream**.
- Alembic migrations.
- Docker + docker-compose.

### 2.6 Deliverables (== CHECKLIST items)

1. Models & migrations: tables `payments` and `outbox`.
2. API endpoints: create + get payment.
3. Consumer: one handler doing everything.
4. Outbox pattern: guaranteed event delivery.
5. Retry: 3 attempts, exponential backoff.
6. Dead Letter Queue for finally-failed messages.
7. Docker: compose with postgres, rabbitmq, api, consumer.
8. Documentation: README with run instructions and examples.

---

## 3. Architecture decisions

| Decision | Choice | Why |
|----------|--------|-----|
| Processes | Two: `api` (FastAPI) and `consumer` (FastStream); one-time `migrate` step in Docker | Clear separation of concerns; matches the task ("one consumer"). |
| Outbox relay location | Background asyncio task inside the **API** process (FastAPI lifespan) | Fewest moving parts; polls outbox every ~1 s, publishes, then sets `published_at`. |
| Delivery guarantee | **At-least-once** | Outbox + ack only after full success; the consumer must be idempotent. |
| Consumer idempotency | Per-step guards: skip processing if `status != pending`; skip webhook if `webhook_sent_at` is set | Makes redelivery / message retries safe. |
| Retry mechanism | **Manual** `retry_async` wrapper (3 attempts, exp backoff: 1 s, 2 s, 4 s) around the handler | FastStream has **no built-in retry** (verified in source). After attempts are exhausted → raise → FastStream auto-`reject`s → RabbitMQ DLX routes the message to the DLQ. |
| Webhook sending | `httpx.AsyncClient`, `POST` JSON, inside the retried handler | One retry policy for the whole "process + notify" job. |
| DLQ | RabbitMQ **DLX**: queue `payments.new` declared with `x-dead-letter-exchange` / `x-dead-letter-routing-key` | Standard, no app-side republishing needed. |
| IDs | `uuid4` | Task says "unique identifier"; simple. |
| DB driver | `asyncpg`; fallback to `psycopg` (v3) if no asyncpg wheel for Python 3.14 | asyncpg 3.14 support may lag; psycopg3 is fully supported by SQLAlchemy async. |
| Layering | **Clean architecture**: `domain` ← `application` ← `infrastructure`, wired in `bootstrap.py` | Business rules stay framework-free and testable; adapters (FastAPI/SQLAlchemy/FastStream/httpx) are swappable. See [`ARCHITECTURE.md`](./ARCHITECTURE.md). |

### 3.1 Message contract (RabbitMQ)

Single event type published to exchange `payments` (direct) with routing key
`payments.new`. Body is a JSON envelope:

```json
{
  "event_id": "uuid4",
  "event_type": "payment.created",
  "aggregate_id": "<payment id>"
}
```

The consumer loads the payment from the DB (it has `webhook_url`, amount,
currency, dates) — no need to duplicate it in the message.

### 3.2 RabbitMQ topology

```
        outbox relay
             |
             v
   exchange "payments" (direct, durable)
             |
             | routing_key = payments.new
             v
   queue "payments.new" (durable)
     args: x-dead-letter-exchange = payments.dlx
           x-dead-letter-routing-key = payments.dead
             |
             | consumer rejects after 3 failed attempts
             v
   exchange "payments.dlx" (direct, durable)
             |
             v
   queue "payments.dead" (durable)  <-- DLQ (monitor / log)
```

## 4. Project structure

Target file layout:

```
├── AGENTS.md                  # agent instructions (this repo)
├── docs/
│   ├── ARCHITECTURE.md        # layered architecture reference
│   ├── IMPLEMENTATION.md      # this document
│   └── CHECKLIST.md           # progress tracker
├── .env.example               # documented env vars
├── .dockerignore
├── .gitignore                 # extend with .env, logs, etc.
├── .python-version            # 3.14
├── pyproject.toml             # deps + scripts
├── Dockerfile                 # multi-stage uv build
├── docker-compose.yml         # db, rabbitmq, migrate, api, consumer
├── entrypoint.sh              # waits for db + rabbitmq, then execs command
├── README.md
├── alembic.ini
├── alembic/
│   ├── env.py                 # async engine setup
│   ├── script.py.mako
│   └── versions/
│       └── 0001_initial.py    # payments + outbox
├── src/test_a/
│   ├── __init__.py            # main() -> runs API via uvicorn
│   ├── bootstrap.py           # composition root: wires use cases + adapters
│   ├── domain/                # business rules (no framework imports)
│   │   ├── __init__.py
│   │   ├── enums.py           # Currency, PaymentStatus
│   │   ├── entities.py        # Payment, OutboxRow dataclasses
│   │   ├── events.py          # PaymentCreatedEvent (outbox/queue contract)
│   │   ├── exceptions.py      # DuplicateKeyError, IdempotencyConflictError
│   │   └── ports.py           # protocols: repositories, UnitOfWork, gateway,
│   │                          #   webhook, clock, event publisher
│   ├── application/           # use cases (orchestration)
│   │   ├── __init__.py
│   │   ├── create_payment.py  # create Payment + outbox row, idempotent
│   │   ├── get_payment.py     # load payment by id
│   │   ├── process_payment.py # consumer pipeline: gateway -> status -> webhook
│   │   └── outbox_relay.py    # poll outbox -> publish -> mark published
│   ├── core/                  # shared, framework-agnostic helpers
│   │   ├── __init__.py
│   │   ├── config.py          # pydantic-settings
│   │   └── retry.py           # retry_async(coro, attempts, backoff)
│   └── infrastructure/        # adapters
│       ├── __init__.py
│       ├── api/
│       │   ├── __init__.py
│       │   ├── app.py         # FastAPI factory, lifespan (outbox relay task)
│       │   ├── schemas.py     # Pydantic v2 request/response models
│       │   ├── security.py    # X-API-Key dependency
│       │   └── routes.py      # POST/GET /api/v1/payments
│       ├── persistence/
│       │   ├── __init__.py
│       │   ├── base.py        # DeclarativeBase
│       │   ├── session.py     # async engine + async_sessionmaker factory
│       │   ├── models.py      # Payment, Outbox (enums from domain)
│       │   └── repositories.py# SQLAlchemy repos + UnitOfWork
│       ├── messaging/
│       │   ├── __init__.py
│       │   ├── topology.py    # exchanges/queues/DLX args
│       │   ├── publisher.py   # RabbitEventPublisher
│       │   └── consumer.py    # FastStream app + handler (+ DLQ monitor)
│       └── services/
│           ├── __init__.py
│           ├── clock.py       # UtcClock
│           ├── gateway.py     # emulated gateway (2-5 s, ~90/10)
│           ├── webhook.py     # httpx sender
│           └── outbox_runner.py  # relay task (asyncio background loop)
└── tests/
    ├── __init__.py
    ├── conftest.py            # NullPool test engine + async httpx client
    ├── test_api.py            # auth, create, idempotency, get, 404
    ├── test_retry.py          # retry_async unit tests
    └── unit/
        ├── __init__.py
        ├── fakes.py           # in-memory fakes (repos, uow, gateway, ...)
        ├── test_create_payment.py
        ├── test_process_payment.py
        └── test_outbox_relay.py
```

## 5. Step-by-step build plan

Order matters: dependencies → models/migrations → API → outbox → consumer →
retry/DLQ → Docker → README → verification.

### Step 0 — Project scaffolding & dependencies

- Keep `uv` layout, Python `3.14`, `uv_build` backend, src-layout.
- Add runtime deps in `pyproject.toml`:
  `fastapi`, `uvicorn[standard]`, `pydantic>=2`, `pydantic-settings`,
  `sqlalchemy[asyncio]>=2`, `asyncpg`, `alembic`, `faststream[rabbit]`,
  `httpx`.
- Add dev deps: `pytest`, `pytest-asyncio`, `ruff`.
- If `asyncpg` fails to build/resolve on 3.14 → swap to
  `psycopg[binary]` and use `postgresql+psycopg://` DSNs.
- Update `[project.scripts]`:
  - `test-a = "test_a:main"` → runs uvicorn for the API;
  - `test-a-consumer = "test_a.infrastructure.messaging.consumer:main"` → runs FastStream.
- Run `uv sync` — must succeed with Python 3.14.
- **Done when:** `uv sync && uv run ruff check src` pass; both scripts import.

### Step 1 — Models & migrations (CHECKLIST #1)

- `db/base.py`: `class Base(DeclarativeBase)` and an
  `async_sessionmaker(expire_on_commit=False)` factory + `engine_from_settings`.
- `db/models.py`:
  - `Currency` / `PaymentStatus` enum columns (use `Enum` with `native_enum=False`
    or plain `String` with a Python-side `enum.Enum`; pick one and stay consistent).
  - `Payment`: fields per §2.1; `UniqueConstraint(idempotency_key)`;
    index on `idempotency_key`.
  - `Outbox`: `id` (BigInteger identity PK), `event_id` (UUID, unique),
    `aggregate_type`, `aggregate_id` (UUID), `event_type`, `payload` (JSONB),
    `created_at`, `published_at` (nullable); partial index
    `ON (published_at IS NULL)` for cheap relay polling.
- Scaffold Alembic async: `alembic init -t async alembic`; make `env.py`
  import the settings DSN and `target_metadata = Base.metadata`.
- Write migration `0001_initial.py` (autogenerate, then review).
- **Done when:** `uv run alembic upgrade head` creates both tables in a real
  PostgreSQL (via `docker compose up -d db`).

### Step 2 — API endpoints (CHECKLIST #2)

- `core/config.py`: `Settings(BaseSettings)` with `env_prefix` (e.g. empty or
  app-specific), fields: `database_url`, `rabbitmq_url`, `api_key`,
  `outbox_poll_interval` (default 1.0 s), `outbox_batch_size` (default 50),
  `gateway_min_delay`/`gateway_max_delay` (2/5 s), `gateway_success_rate` (0.9),
  `retry_attempts` (3), `retry_base_delay` (1.0 s), `webhook_timeout` (10 s).
  Read from env / `.env` (pydantic-settings default behavior).
- `infrastructure/api/security.py`: `require_api_key` dependency → read
  `X-API-Key` header,
  compare with `settings.api_key` (constant-time via `secrets.compare_digest`),
  `401` on mismatch/missing.
- `infrastructure/api/schemas.py` (Pydantic v2):
  - `PaymentCreate`: `amount: Decimal` (gt 0, max 2 dp), `currency` (Literal
    enum), `description: str` (max length), `metadata: dict[str, Any] = {}`,
    `webhook_url: HttpUrl`.
  - `PaymentCreatedResponse`: `payment_id: UUID`, `status`, `created_at`.
  - `PaymentResponse`: full payment info (incl. `webhook_url`, `processed_at`,
    `webhook_sent_at`, `idempotency_key`).
- `infrastructure/persistence/repositories.py`:
  `SqlAlchemyPaymentRepository` / `SqlAlchemyOutboxRepository` /
  `SqlAlchemyUnitOfWork` (implement the ports from `domain/ports.py`).
- `infrastructure/api/routes.py`:
  - `POST` → read `Idempotency-Key` header (FastAPI required header → 422 if
  missing); build Payment +
    Outbox; commit; on `IntegrityError` (duplicate key) → rollback, fetch by
    key, return `202` with existing. Return `202` + `PaymentCreatedResponse`.
  - `GET` → return `PaymentResponse` or `404`.
- `infrastructure/api/app.py`: factory `create_app()`; include router with
  `dependencies=[Depends(require_api_key)]`; lifespan starts the RabbitMQ
  broker + outbox relay (Steps 3-4); root `/` health endpoint.
- `__init__.py`: `main()` runs
  `uvicorn.run("test_a.infrastructure.api.app:app", ...)`.
- **Done when:** curl POST (with `X-API-Key` + `Idempotency-Key`) → `202`;
  duplicate key → same `202`; missing key → 401; GET works; invalid body → 422.

### Step 3 — Outbox pattern (CHECKLIST #4)

- `application/outbox_relay.py`: `OutboxRelayUseCase` — open a `UnitOfWork`,
  select unpublished outbox rows (limit batch), for each: publish
  `PaymentCreatedEvent` via the `EventPublisher` port, then mark published with
  the `Clock`; commit the batch.
- `infrastructure/services/outbox_runner.py`: `OutboxRelayRunner` holding a
  FastStream `RabbitBroker` (url from settings).
  - `start()`: connect broker, declare exchange + queue (`payments`, `payments.new`).
  - `stop()`: cancel the task, close broker.
  - `start_task()`: `asyncio.create_task(run)` — loop → relay one batch → sleep
    `outbox_poll_interval`.
- `infrastructure/messaging/publisher.py`: `RabbitEventPublisher` implements the
  `EventPublisher` port — publishes the envelope to exchange `payments`,
  routing key `payments.new`.
- Wire into `infrastructure/api/app.py` lifespan: start broker + relay task;
  cancel task + stop broker on shutdown.
- **Done when:** POST creates a row in `outbox` with `published_at IS NULL`;
  within ~1 s it is published and `published_at` set; message visible in the
  RabbitMQ management UI queue `payments.new`.

### Step 4 — Consumer: one handler (CHECKLIST #3)

- `infrastructure/services/gateway.py`: `EmulatedGateway.process(payment) ->
  PaymentStatus` — `sleep(random(2,5))`; `random() <= success_rate` →
  `succeeded` else `failed`. Implements the `GatewayClient` port.
- `infrastructure/services/webhook.py`: `HttpWebhookSender.send(payment)` —
  `POST` JSON
  (payment_id, status, amount, currency, created_at, processed_at), raise on
  non-2xx / network errors. Implements the `WebhookSender` port.
- `infrastructure/messaging/consumer.py`:
  - Declare topology per §3.2 with `RabbitQueue` / `RabbitExchange` and DLX
    args on `payments.new`; declare `payments.dead` too.
  - Message model: Pydantic envelope (`event_id`, `event_type`,
    `aggregate_id`).
  - Handler calls `ProcessPaymentUseCase.process(aggregate_id)`, which is
    idempotent per step:
    1. load payment by id; if missing → return (ack, nothing to do).
    2. if `webhook_sent_at` set → return (already fully processed).
    3. if `status == pending` → `gateway.process()` → set `status`,
       `processed_at`, commit.
    4. send webhook (result carries current status) → set `webhook_sent_at`,
       commit.
    5. any exception bubbles up.
  - Wrap the use case call in `retry_async(attempts=3, base_delay=1.0)` — after
    the last attempt, the exception propagates → FastStream rejects → DLX → DLQ.
  - A second subscriber on `payments.dead` logs the payload and acks (DLQ
    monitor).
  - `main()`: build `RabbitBroker(url)`, `FastStream(broker)`, `broker.run()`.
- **Done when:** consumer consumes `payments.new`; payment reaches a terminal
  status in ~2-5 s; webhook received.

### Step 5 — Retry (CHECKLIST #5)

- `core/retry.py`: `async def retry_async(func, attempts, base_delay,
  backoff_factor=2, exceptions=Exception)` — sleeps `base_delay * factor**i`.
  Configurable via settings.
- Applied around the whole consumer handler (§ Step 4).
- **Done when:** a broken webhook URL makes the consumer retry with growing
  delays and then rejects the message (visible in logs); a temporary failure
  recovers on retry.

### Step 6 — DLQ (CHECKLIST #6)

- Queue `payments.new` carries DLX args (§3.2). No application republish.
- DLQ monitor logs dead-lettered messages (`x-death` header contains the reason
  and attempt count).
- **Done when:** with `webhook_url` pointing at a dead endpoint, the message
  ends up in `payments.dead` after 3 attempts; monitor logs it.

### Step 7 — Docker (CHECKLIST #7)

- `Dockerfile` (multi-stage, uv):
  - base `python:3.14-slim`; copy project; `uv sync --frozen --no-dev`;
  - runtime image with `.venv`; entrypoint shell script that **waits for
    db + rabbitmq** (loop with `pg_isready`/TCP check), then runs the command.
- `docker-compose.yml` services:
  - `db`: `postgres:16-alpine`, env `POSTGRES_USER/PASSWORD/DB`, healthcheck
    `pg_isready`.
  - `rabbitmq`: `rabbitmq:3-management-alpine`, healthcheck (rabbitmq-diagnostics
    or `amqp_port`), ports `5672`/`15672`.
  - `migrate`: same image, command `uv run alembic upgrade head`,
    `depends_on: db (healthy)`.
  - `api`: command `uv run uvicorn test_a.infrastructure.api.app:app --host 0.0.0.0 --port 8000`,
    `depends_on: db, rabbitmq, migrate`, `restart: unless-stopped`.
  - `consumer`: command `uv run test-a-consumer`,
    `depends_on: db, rabbitmq, migrate`, `restart: unless-stopped`.
  - Shared env from `.env` (`DATABASE_URL`, `RABBITMQ_URL`, `API_KEY`) using
    compose variables / `${VAR:-default}`.
- **Done when:** `docker compose up --build` boots all services; a payment
  flows end-to-end and the webhook fires.

### Step 8 — Documentation & verification (CHECKLIST #8)

- `README.md`: overview, ASCII architecture, prerequisites, `docker compose up`
  quick start, `.env` reference, curl examples (create with headers, get, list
  DLQ), local dev commands, testing, how to observe DLQ.
- `.env.example`: all settings with defaults and comments.
- **Done when:** README is accurate and a fresh clone can be brought up with the
  documented commands.

### Step 9 — Tests & lint

- `tests/conftest.py`:
  - Env for tests: `ENABLE_OUTBOX_RELAY=false` (no RabbitMQ needed),
    `API_KEY=test-key`; set before importing app modules.
  - A **separate test engine with `poolclass=NullPool`** replaces the shared
    `test_a.infrastructure.persistence.session` engine / `async_session_factory`
    (see Pitfalls §9 for why). The `bootstrap.py` uow factory resolves the
    factory through that module at call time, so the swap is picked up.
  - `clean_db` fixture truncates `payments` + `outbox` before/after each test.
  - `client` fixture: `httpx.AsyncClient` over `ASGITransport(app=create_app())`
    — async, same event loop as the tests.
- `tests/infrastructure/test_api.py`:
  - `401` without / with wrong `X-API-Key`;
  - `POST` → `202` with `payment_id`, `status=pending`, `created_at`;
  - duplicate `Idempotency-Key` → same `payment_id`, still `202`;
  - invalid body (zero amount, missing fields) → `422`;
  - missing `Idempotency-Key` → `422`;
  - `GET` returns full info (incl. `metadata` round-trip); unknown id → `404`.
- `tests/core/test_retry.py`: `retry_async` recovers after transient failures,
  exhausts after `attempts`, sleeps with exponential backoff (`1.0`, `2.0`).
- `tests/domain/test_entities.py`: `Payment` / `OutboxRow` / event defaults,
  enum values.
- `tests/application/`: use-case tests driven by the in-memory fakes in
  `tests/application/fakes.py` (`FakeUnitOfWork`, `FakeGateway`,
  `FakeWebhookSender`, `FakeClock`, `FakeEventPublisher`) — no DB, no network:
  - `test_create_payment.py` — payment + outbox row in one txn, idempotent
    duplicate, conflict when the existing row is missing;
  - `test_process_payment.py` — success/failure, idempotent skip-guards, retry
    of a failed webhook never re-runs the gateway;
  - `test_outbox_relay.py` — publish-all, batch limit, no-op on empty outbox.
- Run `uv run ruff check src tests`, `uv run ty check src tests` and
  `uv run pytest` (needs a reachable PostgreSQL; set `DATABASE_URL` or use
  `docker compose up db`) before finishing.
- **Done when:** all tests pass with `uv run pytest`; ruff and ty are clean.

---

## 6. API contract examples

**Create:**

```http
POST /api/v1/payments HTTP/1.1
Host: localhost:8000
X-API-Key: secret-key
Idempotency-Key: a1b2c3d4-...
Content-Type: application/json

{
  "amount": "100.00",
  "currency": "RUB",
  "description": "Order #123",
  "metadata": {"customer_id": 42},
  "webhook_url": "https://example.com/webhook"
}
```

**Response 202:**

```json
{
  "payment_id": "3f8b9f0e-...",
  "status": "pending",
  "created_at": "2026-08-15T12:00:00Z"
}
```

**Get → 200:**

```json
{
  "id": "3f8b9f0e-...",
  "amount": "100.00",
  "currency": "RUB",
  "description": "Order #123",
  "metadata": {"customer_id": 42},
  "status": "succeeded",
  "idempotency_key": "a1b2c3d4-...",
  "webhook_url": "https://example.com/webhook",
  "created_at": "2026-08-15T12:00:00Z",
  "processed_at": "2026-08-15T12:00:03Z",
  "webhook_sent_at": "2026-08-15T12:00:03Z"
}
```

## 7. Environment variables (`.env.example`)

| Variable              | Default                             | Purpose                        |
|-----------------------|-------------------------------------|--------------------------------|
| `DATABASE_URL`        | `postgresql+asyncpg://pay:pay@localhost:5432/payments` | DB DSN   |
| `RABBITMQ_URL`        | `amqp://guest:guest@localhost:5672/` | RabbitMQ DSN                   |
| `API_KEY`             | `change-me`                         | static key for `X-API-Key`     |
| `OUTBOX_POLL_INTERVAL`| `1.0`                               | relay poll period (s)          |
| `OUTBOX_BATCH_SIZE`   | `50`                                | relay batch size               |
| `GATEWAY_MIN_DELAY`   | `2`                                 | emulation delay range (s)      |
| `GATEWAY_MAX_DELAY`   | `5`                                 | emulation delay range (s)      |
| `GATEWAY_SUCCESS_RATE`| `0.9`                               | success probability (0..1)     |
| `RETRY_ATTEMPTS`      | `3`                                 | consumer retry count           |
| `RETRY_BASE_DELAY`    | `1.0`                               | first retry delay (s)          |
| `WEBHOOK_TIMEOUT`     | `10`                                | webhook HTTP timeout (s)       |

## 8. Verification (smoke scenario)

1. `docker compose up --build -d` — all services healthy.
2. `POST /api/v1/payments` with headers → expect `202`.
3. Repeat the same `Idempotency-Key` → expect the same `payment_id`.
4. Watch consumer logs: processing starts ~2-5 s later.
5. GET the payment → `status` is `succeeded` or `failed`, `processed_at` set.
6. Point a local echo server at `webhook_url` (e.g. a one-liner HTTP server
   printing POST bodies) → verify the webhook fires with the result.
7. Point `webhook_url` at a dead endpoint → verify 3 retries with growing
   delays, then the message lands in `payments.dead`.
8. `uv run ruff check src && uv run pytest`.

## 9. Pitfalls (do not re-research)

- FastStream `subscriber` has **no built-in retry** — manual `retry_async`.
- On handler exception FastStream auto-`reject`s → that is exactly what makes
  the **DLX → DLQ** path work. Do not `no_ack=True`.
- `RabbitQueue(..., arguments={"x-dead-letter-exchange": ...})` — DLX args are
  queue-level, set on the source queue.
- `JSONB` needs PostgreSQL; do **not** use SQLite for tests (or provide a
  JSON-compatible fallback only for non-DB unit tests).
- asyncpg may lack a Python 3.14 wheel → psycopg3 fallback (DSN scheme
  `postgresql+psycopg://`).
- Publish is at-least-once: the consumer must be idempotent (status /
  `webhook_sent_at` guards) — do not skip this.
- Use `secrets.compare_digest` for the API key check.
- **Do not reuse one async SQLAlchemy engine across multiple event loops.**
  `TestClient` runs the app in its own anyio portal loop while
  `asyncio.run(...)` spins up (and closes) a different loop → asyncpg raises
  `RuntimeError: Event loop is closed` / `AttributeError: 'NoneType' object
  has no attribute 'send'` on pooled connections. In tests use
  `poolclass=NullPool` (fresh connection per call, bound to the current loop)
  and an async `httpx.AsyncClient` over `ASGITransport` so tests, fixtures and
  DB access share one loop.
- Keep the layers honest: `domain/` has no framework imports, `application/`
  depends only on `domain/ports.py`, adapters live in `infrastructure/`.
  Wire adapters into use cases only in `bootstrap.py`.
- The uow factory in `bootstrap.py` must resolve `async_session_factory`
  through the `test_a.infrastructure.persistence.session` module **at call
  time** (so `tests/conftest.py` can swap it); do not bind the factory into the
  closure at import time.
