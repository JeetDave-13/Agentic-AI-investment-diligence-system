import asyncio
import json
import time

from app.services.response_cache import ResponseCache


def test_cache_miss(tmp_path):
    cache = ResponseCache(tmp_path, ttl_seconds=60)
    key = cache.build_key("prompt", None, "gemini", "model", 0.0, None)
    assert asyncio.run(cache.get(key)) is None


def test_cache_hit(tmp_path):
    cache = ResponseCache(tmp_path, ttl_seconds=60)
    key = cache.build_key("prompt", "system", "groq", "model", 0.2, {"type": "json"})
    asyncio.run(cache.set(key, {"text": "answer", "provider": "groq", "model": "model"}))
    result = asyncio.run(cache.get(key))
    assert result == {"text": "answer", "provider": "groq", "model": "model"}


def test_cache_expiry(tmp_path):
    cache = ResponseCache(tmp_path, ttl_seconds=1)
    key = cache.build_key("prompt", None, "ollama", "model", 0.0, None)
    asyncio.run(cache.set(key, {"text": "old", "provider": "ollama", "model": "model"}))

    path = cache._path(key)
    record = json.loads(path.read_text(encoding="utf-8"))
    record["created_at"] = time.time() - 10
    path.write_text(json.dumps(record), encoding="utf-8")

    assert asyncio.run(cache.get(key)) is None
    assert not path.exists()


def test_corrupted_cache_is_removed(tmp_path):
    cache = ResponseCache(tmp_path, ttl_seconds=60)
    key = cache.build_key("bad", None, "gemini", "model", 0.0, None)
    cache.directory.mkdir(parents=True, exist_ok=True)
    path = cache._path(key)
    path.write_text("{not valid json", encoding="utf-8")

    assert asyncio.run(cache.get(key)) is None
    assert not path.exists()


def test_cache_can_be_disabled(tmp_path):
    cache = ResponseCache(tmp_path, ttl_seconds=60, enabled=False)
    key = cache.build_key("prompt", None, "gemini", "model", 0.0, None)
    asyncio.run(cache.set(key, {"text": "answer", "provider": "gemini", "model": "model"}))
    assert asyncio.run(cache.get(key)) is None


def test_cache_key_includes_all_request_fields(tmp_path):
    cache = ResponseCache(tmp_path)
    first = cache.build_key("prompt", "system", "gemini", "model-a", 0.0, None)
    second = cache.build_key("prompt", "system", "gemini", "model-b", 0.0, None)
    third = cache.build_key("prompt", "system", "gemini", "model-a", 0.5, None)
    assert first != second
    assert first != third
