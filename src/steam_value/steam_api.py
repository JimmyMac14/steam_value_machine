"""Clients for the keyless public Steam / SteamSpy endpoints.

Every function returns a normalized shape (or None) so the rest of the
code never touches raw API responses. Delisted apps, region-locked
games, and empty review sets all come back as None/empty rather than
raising.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote

from steam_value.cache import get_json, get_text
from steam_value.scoring import Review

WISHLIST_URL = (
    "https://api.steampowered.com/IWishlistService/GetWishlist/v1/?steamid={steamid}"
)
APPDETAILS_URL = (
    "https://store.steampowered.com/api/appdetails?appids={appid}&cc=us&l=english"
)
STEAMSPY_URL = "https://steamspy.com/api.php?request=appdetails&appid={appid}"
REVIEWS_URL = (
    "https://store.steampowered.com/appreviews/{appid}"
    "?json=1&language=english&filter=all&purchase_type=all&num_per_page=100"
)
STORESEARCH_URL = "https://store.steampowered.com/api/storesearch/?term={term}&cc=us&l=english"
VANITY_XML_URL = "https://steamcommunity.com/id/{vanity}/?xml=1"


@dataclass
class AppDetails:
    appid: int
    name: str
    type: str
    is_free: bool
    price_usd: float | None  # None = unpriced (unreleased / no US listing)
    discount_percent: int
    coming_soon: bool


@dataclass
class SpyDetails:
    appid: int
    name: str
    median_forever_hours: float
    tags: list[str] = field(default_factory=list)  # ordered by tag votes


def resolve_steamid(value: str) -> str | None:
    """Accept a steamid64, a /profiles/ or /id/ URL, or a bare vanity name."""
    value = value.strip().rstrip("/")
    if re.fullmatch(r"\d{17}", value):
        return value
    m = re.search(r"/profiles/(\d{17})", value)
    if m:
        return m.group(1)
    m = re.search(r"/id/([^/?#]+)", value)
    vanity = m.group(1) if m else value
    xml = get_text(VANITY_XML_URL.format(vanity=quote(vanity)))
    if xml:
        m = re.search(r"<steamID64>(\d+)</steamID64>", xml)
        if m:
            return m.group(1)
    return None


def fetch_wishlist(steamid: str) -> list[int] | None:
    """Wishlist appids, or None if the wishlist is private/unavailable."""
    data = get_json(WISHLIST_URL.format(steamid=steamid))
    if not isinstance(data, dict):
        return None
    items = data.get("response", {}).get("items")
    if items is None:
        return None
    appids = []
    for item in items:
        appid = item.get("appid") if isinstance(item, dict) else None
        if appid:
            appids.append(int(appid))
    return appids


def fetch_appdetails(appid: int) -> AppDetails | None:
    """Store details, or None for delisted/region-locked/unknown apps."""
    data = get_json(APPDETAILS_URL.format(appid=appid))
    if not isinstance(data, dict):
        return None
    entry = data.get(str(appid))
    if not isinstance(entry, dict) or not entry.get("success"):
        return None
    d = entry.get("data")
    if not isinstance(d, dict):
        return None
    price = d.get("price_overview")
    price_usd = None
    discount = 0
    if isinstance(price, dict) and price.get("final") is not None:
        price_usd = price["final"] / 100.0
        discount = int(price.get("discount_percent") or 0)
    return AppDetails(
        appid=appid,
        name=d.get("name", f"app {appid}"),
        type=d.get("type", "unknown"),
        is_free=bool(d.get("is_free")),
        price_usd=price_usd,
        discount_percent=discount,
        coming_soon=bool(d.get("release_date", {}).get("coming_soon")),
    )


def fetch_steamspy(appid: int) -> SpyDetails | None:
    data = get_json(STEAMSPY_URL.format(appid=appid))
    if not isinstance(data, dict) or "appid" not in data:
        return None
    raw_tags = data.get("tags")
    # SteamSpy returns {} games as "tags": [] (empty list) instead of a dict
    if isinstance(raw_tags, dict):
        tags = [t for t, _ in sorted(raw_tags.items(), key=lambda kv: -kv[1])]
    else:
        tags = []
    try:
        median_minutes = float(data.get("median_forever") or 0)
    except (TypeError, ValueError):
        median_minutes = 0.0
    return SpyDetails(
        appid=appid,
        name=data.get("name") or f"app {appid}",
        median_forever_hours=median_minutes / 60.0,
        tags=tags,
    )


def fetch_review_summary(appid: int) -> tuple[int, int]:
    """Overall (total_positive, total_reviews) across all Steam reviews.

    Reads the same cached response as fetch_reviews, so it costs no
    extra request. Returns (0, 0) when unavailable.
    """
    data = get_json(REVIEWS_URL.format(appid=appid))
    if not isinstance(data, dict) or data.get("success") != 1:
        return (0, 0)
    summary = data.get("query_summary") or {}
    try:
        return (int(summary.get("total_positive") or 0),
                int(summary.get("total_reviews") or 0))
    except (TypeError, ValueError):
        return (0, 0)


def fetch_reviews(appid: int) -> list[Review]:
    """Up to 100 English reviews; empty list when there are none."""
    data = get_json(REVIEWS_URL.format(appid=appid))
    if not isinstance(data, dict) or data.get("success") != 1:
        return []
    reviews = []
    for r in data.get("reviews") or []:
        if not isinstance(r, dict):
            continue
        author = r.get("author") or {}
        try:
            playtime = float(author.get("playtime_forever") or 0)
        except (TypeError, ValueError):
            playtime = 0.0
        reviews.append(
            Review(
                text=r.get("review") or "",
                voted_up=bool(r.get("voted_up")),
                playtime_minutes=playtime,
            )
        )
    return reviews


def search_store(term: str) -> list[dict]:
    """Name search for calibration: [{appid, name}] in store order."""
    data = get_json(STORESEARCH_URL.format(term=quote(term)))
    if not isinstance(data, dict):
        return []
    results = []
    for item in data.get("items") or []:
        if isinstance(item, dict) and item.get("id"):
            results.append({"appid": int(item["id"]), "name": item.get("name", "?")})
    return results
