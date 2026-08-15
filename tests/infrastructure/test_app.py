import httpx

import test_a
import test_a.infrastructure.api.app as app_module
from test_a.core.config import Settings


def test_cli_main_runs_uvicorn(monkeypatch) -> None:
    calls: list[tuple[str, str, int]] = []

    def fake_run(app: str, host: str, port: int) -> None:
        calls.append((app, host, port))

    monkeypatch.setattr(test_a.uvicorn, "run", fake_run)

    test_a.main()

    assert calls == [("test_a.infrastructure.api.app:app", "0.0.0.0", 8000)]


async def test_health(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


class FakeRelayRunner:
    instances: list[FakeRelayRunner] = []

    def __init__(self, broker: object, use_case: object, settings: Settings) -> None:
        self.broker = broker
        self.use_case = use_case
        self.settings = settings
        self.started = False
        self.task_started = False
        self.stopped = False
        FakeRelayRunner.instances.append(self)

    async def start(self) -> None:
        self.started = True

    def start_task(self) -> None:
        self.task_started = True

    async def stop(self) -> None:
        self.stopped = True


async def test_lifespan_starts_and_stops_relay(monkeypatch) -> None:
    FakeRelayRunner.instances.clear()
    settings = Settings(enable_outbox_relay=True)
    monkeypatch.setattr(app_module, "get_settings", lambda: settings)
    monkeypatch.setattr(app_module, "RabbitBroker", lambda url: object())
    monkeypatch.setattr(app_module, "build_relay_use_case", lambda broker, settings: object())
    monkeypatch.setattr(app_module, "OutboxRelayRunner", FakeRelayRunner)

    app = app_module.create_app()
    async with app.router.lifespan_context(app):
        pass

    runner = FakeRelayRunner.instances[-1]
    assert runner.started is True
    assert runner.task_started is True
    assert runner.stopped is True


async def test_lifespan_skips_relay_when_disabled(monkeypatch) -> None:
    FakeRelayRunner.instances.clear()
    monkeypatch.setattr(app_module, "get_settings", lambda: Settings(enable_outbox_relay=False))
    brokers: list = []
    monkeypatch.setattr(app_module, "RabbitBroker", lambda url: brokers.append(url))

    app = app_module.create_app()
    async with app.router.lifespan_context(app):
        pass

    assert brokers == []
    assert FakeRelayRunner.instances == []
