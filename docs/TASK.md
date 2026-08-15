# Task: Async Payment-Processing Service

Original assessment (source of truth for the requirements implemented in this
repository).

## Description

Implement a microservice for asynchronous payment processing. The service
accepts payment requests, processes them through an external payment gateway
(emulated) and notifies the client of the result via a **webhook**.

## Entity

**Payment**

- `id` — unique identifier
- `amount` — decimal
- `currency` — `RUB`, `USD`, `EUR`
- `description` — string
- `metadata` — JSON field for extra information
- `status` — `pending`, `succeeded`, `failed`
- `idempotency_key` — unique key protecting against duplicates
- `webhook_url` — notification URL
- creation and processing timestamps

## API

1. **Create payment** — `POST /api/v1/payments`
   - Header: `Idempotency-Key` (required)
   - Body: amount, currency, description, metadata, webhook_url
   - Response: `202 Accepted`, `payment_id`, status, `created_at`
2. **Get payment** — `GET /api/v1/payments/{payment_id}`
   - Response: detailed payment information

## Message broker

- Creating a payment publishes an event to the queue `payments.new`.
- One consumer:
  - receives the message from the queue;
  - emulates payment processing (2–5 s, 90 % success, 10 % failure);
  - updates the status in the database;
  - sends a webhook notification to the configured URL;
  - retries on send errors.

## Delivery guarantees

- **Outbox pattern** for guaranteed event publication
- **Idempotency key** to protect against duplicates
- **Dead Letter Queue** for messages not processed after 3 attempts

## Authentication

- Static API key in the `X-API-Key` header for all endpoints

## Tech stack

- FastAPI + Pydantic v2
- SQLAlchemy 2.0 (async mode)
- PostgreSQL
- RabbitMQ (FastStream)
- Alembic (migrations)
- Docker + docker-compose

## Required deliverables

1. Models and migrations: `payments` and `outbox` tables
2. API endpoints: create and get payment
3. Consumer: a single handler doing everything
4. Outbox pattern: guaranteed event delivery
5. Retry: 3 attempts with exponential backoff
6. Dead Letter Queue: for definitively failed messages
7. Docker: compose file with postgres, rabbitmq, api, consumer
8. Documentation: README with run instructions and examples

## Assessment criteria

- Architecture and code cleanliness
- Correct Outbox pattern implementation
- RabbitMQ handling (queues, exchanges, DLQ)
- Idempotency
- Error handling and retry logic
- Working Docker environment
