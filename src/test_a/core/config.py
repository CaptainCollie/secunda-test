from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://pay:pay@localhost:5432/payments"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    api_key: str = "change-me"

    outbox_poll_interval: float = 1.0
    outbox_batch_size: int = 50
    enable_outbox_relay: bool = True

    gateway_min_delay: float = 2.0
    gateway_max_delay: float = 5.0
    gateway_success_rate: float = 0.9

    retry_attempts: int = 3
    retry_base_delay: float = 1.0
    retry_backoff_factor: float = 2.0

    webhook_timeout: float = 10.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
