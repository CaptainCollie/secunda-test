# Architecture

This document describes the **internal** architecture of the service. Read it
together with [`IMPLEMENTATION.md`](./IMPLEMENTATION.md) (requirements + build
steps) and [`CHECKLIST.md`](./CHECKLIST.md) (progress tracker).

## High-level view

The service is a **layered (clean) architecture**:

```
         ┌────────────────────────────────────────────┐
         │             infrastructure                 │   adapters / frameworks
         │  api · persistence · messaging · services  │   (FastAPI, SQLAlchemy,
         └───────────────────▲────────────────────────┘    FastStream, httpx, RabbitMQ)
                             │ implements ports
         ┌───────────────────┴────────────────────────┐
         │              application                   │   use cases (orchestration)
         │  create_payment · get_payment ·            │
         │  process_payment · outbox_relay            │
         └───────────────────▲────────────────────────┘
                             │ depends on ports
         ┌───────────────────┴────────────────────────┐
         │                 domain                     │   business rules, no I/O
         │  entities · enums · events · exceptions    │
         │  ports (abstract interfaces)               │
         └────────────────────────────────────────────┘
```

**Dependency rule:** `domain` <- `application` <- `infrastructure`. A lower
layer never imports an upper layer. `bootstrap.py` is the only place that wires
concrete adapters into use cases.

## Layers

### `domain/` — business rules, no framework imports

| File           | Contents                                                        |
|----------------|-----------------------------------------------------------------|
| `enums.py`     | `Currency` (`RUB`/`USD`/`EUR`), `PaymentStatus` (`pending`/`succeeded`/`failed`) |
| `entities.py`  | `Payment` and `OutboxRow` dataclasses                          |
| `events.py`    | `PaymentCreatedEvent` — the outbox / queue message contract    |
| `exceptions.py`| `DuplicateKeyError`, `IdempotencyConflictError`                |
| `ports.py`     | `Protocol`s: `PaymentRepository`, `OutboxRepository`, `UnitOfWork`, `GatewayClient`, `WebhookSender`, `Clock`, `EventPublisher` |

### `application/` — use cases

| File                | Responsibility                                                                 |
|---------------------|---------------------------------------------------------------------------------|
| `create_payment.py` | Create `Payment` + outbox row in one transaction; on `DuplicateKeyError` roll back, reload by idempotency key and return the existing payment |
| `get_payment.py`    | Load one payment by id                                                          |
| `process_payment.py`| Consumer pipeline: load → emulate gateway → persist status + `processed_at` (commit) → send webhook → persist `webhook_sent_at` (commit) |
| `outbox_relay.py`   | Poll unpublished rows → publish `PaymentCreatedEvent` → mark published (commit) |

### `infrastructure/` — adapters

| Package         | Adapter                                                        |
|-----------------|----------------------------------------------------------------|
| `api/`          | FastAPI app factory + lifespan, routes, Pydantic schemas, `X-API-Key` dependency |
| `persistence/`  | async engine/session, SQLAlchemy `Base` + models, repository + `UnitOfWork` implementations |
| `messaging/`    | RabbitMQ topology (exchanges/queues/DLX), event publisher, FastStream consumer (retry + DLQ monitor) |
| `services/`     | emulated gateway, httpx webhook sender, `UtcClock`, outbox relay runner (asyncio task) |

### `bootstrap.py` — composition root

Builds the use cases and adapters from settings:

- `build_uow_factory()` → `Callable[[], UnitOfWork]` backed by the async session factory.
- `build_create_payment_use_case()` / `build_get_payment_use_case()`
- `build_process_payment_use_case(settings)`
- `build_relay_use_case(broker, settings)`

Adapters must **not** construct their own subsystems; go through `bootstrap`.

## Ports (dependency inversion)

| Port               | Implemented by                              | Used by                    |
|--------------------|---------------------------------------------|----------------------------|
| `UnitOfWork`       | `SqlAlchemyUnitOfWork`                      | all use cases              |
| `PaymentRepository`| `SqlAlchemyPaymentRepository`               | create / get / process     |
| `OutboxRepository` | `SqlAlchemyOutboxRepository`                | create / relay             |
| `GatewayClient`    | `EmulatedGateway`                           | process                    |
| `WebhookSender`    | `HttpWebhookSender`                         | process                    |
| `Clock`            | `UtcClock`                                  | process / relay            |
| `EventPublisher`   | `RabbitEventPublisher`                      | relay                      |

## Transaction rules

- **API create** uses one `UnitOfWork` per request (opened inside the use case).
  Payment + outbox row are committed atomically; duplicates are rolled back and
  resolved idempotently.
- **Consumer** uses one `UnitOfWork` per message attempt. The gateway update is
  committed **before** the webhook is sent: a webhook failure is retried without
  re-running the gateway (the `status != pending` guard skips it) — see
  `process_payment.py`.
- **Outbox relay** selects rows with `FOR UPDATE SKIP LOCKED`; `published_at` is
  set after a successful publish and committed in a single batch.

## RabbitMQ topology

```
        outbox relay (in api process)
             │
             ▼
   exchange "payments" (direct, durable)
             │ routing_key = payments.new
             ▼
   queue "payments.new" (durable)
     args: x-dead-letter-exchange = payments.dlx
           x-dead-letter-routing-key = payments.dead
             │ consumer rejects after 3 failed attempts
             ▼
   exchange "payments.dlx" (direct, durable)
             ▼
   queue "payments.dead" (durable)   <-- DLQ (logged by monitor)
```

Message contract (`PaymentCreatedEvent`), published as JSON:

```json
{ "event_id": "uuid4", "event_type": "payment.created", "aggregate_id": "<payment id>" }
```

## Adding a feature

1. Put the business rule in `domain/` (entity, enum, exception, or a new port).
2. Add the orchestration in `application/` — a use case depending only on ports.
3. Implement any new port in `infrastructure/`.
4. Wire it in `bootstrap.py`.
5. Cover it with a unit test using the fakes in `tests/application/fakes.py`.

## Testing strategy

Tests mirror the app layers: `tests/application/`, `tests/core/`,
`tests/domain/`, `tests/infrastructure/`.

- `tests/application/` — use-case tests with in-memory fakes (no DB, no
  network) in `tests/application/fakes.py`.
- `tests/domain/` — entity/enum/event rules.
- `tests/core/` — framework-agnostic helpers (e.g. `retry_async`).
- `tests/infrastructure/test_api.py` — API tests against a real PostgreSQL (a
  `NullPool` test engine replaces the session factory in `tests/conftest.py`).
- End-to-end smoke — `docker compose up --build` (see `CHECKLIST.md`).
