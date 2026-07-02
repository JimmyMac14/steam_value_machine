"""Throttled HTTP fetching with a local JSON cache.

Steam throttles bursts, so uncached requests are spaced out by a fixed
delay and every successful response is cached on disk with a TTL.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import requests

CACHE_DIR = Path(".svm_cache")
CACHE_TTL_SECONDS = 3 * 24 * 3600  # 3 days
REQUEST_DELAY_SECONDS = 1.5
USER_AGENT = "steam-value/0.1 (+https://github.com/JimmyMac14/steam_value_machine)"

_last_request_at = 0.0


def _cache_path(url: str) -> Path:
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{key}.json"


def _read_cache(url: str) -> dict | list | None:
    path = _cache_path(url)
    if not path.exists():
        return None
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if time.time() - entry.get("fetched_at", 0) > CACHE_TTL_SECONDS:
        return None
    return entry.get("data")


def _write_cache(url: str, data) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    entry = {"fetched_at": time.time(), "url": url, "data": data}
    _cache_path(url).write_text(json.dumps(entry), encoding="utf-8")


def _throttle() -> None:
    global _last_request_at
    wait = REQUEST_DELAY_SECONDS - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def get_json(url: str, *, timeout: float = 20.0):
    """Fetch a JSON document, using the local cache when fresh.

    Returns the parsed JSON, or None on network errors, HTTP errors,
    or non-JSON responses. Only valid JSON responses are cached.
    """
    cached = _read_cache(url)
    if cached is not None:
        return cached
    _throttle()
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        return None
    _write_cache(url, data)
    return data


def get_text(url: str, *, timeout: float = 20.0) -> str | None:
    """Fetch a text document (used for steamcommunity vanity XML). Uncached."""
    _throttle()
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        resp.raise_for_status()
        return resp.text
    except requests.RequestException:
        return None
