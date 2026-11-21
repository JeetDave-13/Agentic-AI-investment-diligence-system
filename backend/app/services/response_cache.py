import asyncio
import hashlib
import json
import time
import uuid
from pathlib import Path
from typing import Any


class ResponseCache:
    def __init__(
        self,
        directory: str | Path,
        ttl_seconds: int = 86400,
        enabled: bool = True,
    ) -> None:
        self.directory = Path(directory)
        self.ttl_seconds = max(0, ttl_seconds)
        self.enabled = enabled
        self._locks: dict[str, asyncio.Lock] = {}
        self._lock_guard = asyncio.Lock()

    @staticmethod
    def build_key(
        prompt: str,
        system_prompt: str | None,
        provider: str,
        model: str,
        temperature: float,
        response_format: dict | None,
    ) -> str:
        payload = {
            "prompt": prompt,
            "system_prompt": system_prompt,
            "provider": provider,
            "model": model,
            "temperature": temperature,
            "response_format": response_format,
        }
        encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    async def _get_lock(self, key: str) -> asyncio.Lock:
        async with self._lock_guard:
            return self._locks.setdefault(key, asyncio.Lock())

    async def get(self, key: str) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        path = self._path(key)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            created_at = float(data["created_at"])
            text = data["text"]
            provider = data["provider"]
            model = data["model"]
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            try:
                path.unlink()
            except OSError:
                pass
            return None

        if time.time() - created_at > self.ttl_seconds:
            try:
                path.unlink()
            except OSError:
                pass
            return None
        if not isinstance(text, str) or not isinstance(provider, str) or not isinstance(model, str):
            try:
                path.unlink()
            except OSError:
                pass
            return None
        return {"text": text, "provider": provider, "model": model}

    async def set(self, key: str, value: dict[str, Any]) -> None:
        if not self.enabled:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        record = {
            "text": value["text"],
            "provider": value["provider"],
            "model": value["model"],
            "created_at": time.time(),
        }
        path = self._path(key)
        temp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(
                json.dumps(record, ensure_ascii=False),
                encoding="utf-8",
            )
            temp_path.replace(path)
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass

    async def lock(self, key: str):
        return await self._get_lock(key)
