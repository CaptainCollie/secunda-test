from datetime import UTC, datetime, timedelta

from test_a.infrastructure.services.clock import UtcClock


def test_utc_clock_returns_tz_aware_now() -> None:
    before = datetime.now(UTC)
    now = UtcClock().now()
    after = datetime.now(UTC)

    assert now.tzinfo is UTC
    assert before - timedelta(seconds=5) <= now <= after + timedelta(seconds=5)
