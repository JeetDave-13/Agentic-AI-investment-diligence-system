import json
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from app.services.response_cache import ResponseCache

T = TypeVar("T")


class ResearchResponseCache:
    """Cache source search/fetch payloads using the model cache's disk format."""

    def __init__(self, cache: ResponseCache) -> None:
        self.cache = cache

    async def get_or_load(
        self,
        provider: str,
        operation: str,
        request: dict[str, Any],
        loader: Callable[[], Awaitable[T]],
    ) -> T:
        key = self.cache.build_key(
            prompt=json.dumps(request, sort_keys=True, ensure_ascii=False),
            system_prompt=None,
            provider=f"research:{provider}",
            model="research-cache-v1",
            temperature=0.0,
            response_format={"operation": operation},
        )
        cached = await self.cache.get(key)
        if cached is not None:
            return json.loads(cached["text"])

        lock = await self.cache.lock(key)
        async with lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return json.loads(cached["text"])
            result = await loader()
            payload = json.dumps(result, ensure_ascii=False, sort_keys=True)
            await self.cache.set(
                key,
                {
                    "text": payload,
                    "provider": f"research:{provider}",
                    "model": "research-cache-v1",
                },
            )
            return result
