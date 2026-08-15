from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from faststream.rabbit import RabbitBroker

from test_a.bootstrap import build_relay_use_case
from test_a.core.config import get_settings
from test_a.infrastructure.api.routes import router
from test_a.infrastructure.services.outbox_runner import OutboxRelayRunner


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        relay: OutboxRelayRunner | None = None
        if settings.enable_outbox_relay:
            broker = RabbitBroker(settings.rabbitmq_url)
            relay = OutboxRelayRunner(
                broker,
                build_relay_use_case(broker, settings),
                settings,
            )
            await relay.start()
            relay.start_task()
        try:
            yield
        finally:
            if relay is not None:
                await relay.stop()

    app = FastAPI(title="Payment Processing API", version="0.1.0", lifespan=lifespan)
    app.include_router(router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
