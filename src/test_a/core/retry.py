import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


async def retry_async[**P, T](
    func: Callable[P, Awaitable[T]],
    attempts: int,
    base_delay: float,
    backoff_factor: float = 2.0,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
    *args: P.args,
    **kwargs: P.kwargs,
) -> T:
    for attempt in range(attempts):
        try:
            return await func(*args, **kwargs)
        except exceptions as exc:
            if attempt == attempts - 1:
                raise exc
            delay = base_delay * (backoff_factor**attempt)
            logger.warning(
                "attempt %d/%d failed (%s); retrying in %.2fs",
                attempt + 1,
                attempts,
                exc,
                delay,
            )
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")
