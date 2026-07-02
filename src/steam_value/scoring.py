"""Pure scoring functions: H_eff curve, engagement (E) and memorability (M).

Score = (H_eff * E * M * T) / P. A score of 1.0 means "fair deal at
$1 per ordinary hour of play"; higher is better.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

FREE_PRICE_FLOOR = 0.99  # avoid dividing by zero for free games

# Hours of full credit, then 50% credit, then 25% credit, hard cap.
FULL_CREDIT_HOURS = 25.0
HALF_CREDIT_UNTIL = 100.0
EFFECTIVE_HOURS_CAP = 120.0

BOUNCE_THRESHOLD_MINUTES = 60

ENGAGEMENT_PHRASES = (
    "couldn't put it down",
    "couldnt put it down",
    "can't put it down",
    "cant put it down",
    "one more run",
    "one more turn",
    "one more game",
    "just one more",
    "hooked",
    "addictive",
    "addicting",
    "lost track of time",
    "can't stop playing",
    "cant stop playing",
    "stayed up all night",
    "played all night",
    "where did the time go",
    "time flew",
)

MEMORABILITY_PHRASES = (
    "masterpiece",
    "still think about",
    "still thinking about",
    "months later",
    "years later",
    "stuck with me",
    "stayed with me",
    "stays with you",
    "never forget",
    "unforgettable",
    "still holds up",
    "changed my life",
    "changed the way i",
    "keep coming back",
    "came back to it",
)


@dataclass
class Review:
    """The slice of a Steam review that scoring cares about."""

    text: str
    voted_up: bool
    playtime_minutes: float


def effective_hours(hours: float, max_hours: float | None = None) -> float:
    """Diminishing-returns playtime credit.

    Full credit to 25h, 50% credit for 25-100h, 25% credit beyond 100h,
    capped at 120 effective hours. Punishes bloat so infinite grind
    games can't dominate the ranking.

    max_hours truncates raw playtime before the curve applies: hours you
    would never actually play earn no credit at all.
    """
    if max_hours is not None:
        hours = min(hours, max_hours)
    if hours <= 0:
        return 0.0
    eff = min(hours, FULL_CREDIT_HOURS)
    if hours > FULL_CREDIT_HOURS:
        eff += 0.5 * (min(hours, HALF_CREDIT_UNTIL) - FULL_CREDIT_HOURS)
    if hours > HALF_CREDIT_UNTIL:
        eff += 0.25 * (hours - HALF_CREDIT_UNTIL)
    return min(eff, EFFECTIVE_HOURS_CAP)


def _phrase_rate(reviews: list[Review], phrases: tuple[str, ...]) -> float:
    """Fraction of reviews containing at least one of the given phrases."""
    if not reviews:
        return 0.0
    hits = sum(
        1
        for r in reviews
        if any(p in r.text.lower() for p in phrases)
    )
    return hits / len(reviews)


def engagement_multiplier(reviews: list[Review]) -> float:
    """E in [0.5, 3.0]: how intense each hour of play is.

    Driven by the rate of engagement phrases in review text, boosted by
    the overall positive ratio and penalized by the bounce rate (the
    fraction of reviewers who quit within an hour). With no reviews,
    stays neutral at 1.0.
    """
    if not reviews:
        return 1.0
    phrase_rate = _phrase_rate(reviews, ENGAGEMENT_PHRASES)
    positive_ratio = sum(1 for r in reviews if r.voted_up) / len(reviews)
    bounce_rate = (
        sum(1 for r in reviews if r.playtime_minutes < BOUNCE_THRESHOLD_MINUTES)
        / len(reviews)
    )
    # Neutral baseline: no engagement phrases, 70% positive, no bounces -> 1.0
    e = 1.0 + 2.5 * phrase_rate + 1.0 * (positive_ratio - 0.7) - 1.0 * bounce_rate
    return max(0.5, min(3.0, e))


def memorability_multiplier(reviews: list[Review]) -> float:
    """M in [1.0, 2.0]: whether the game keeps paying off after you stop.

    Driven by retrospective language ("masterpiece", "months later") plus
    median review length as an effort proxy - people write essays about
    games that stuck with them, one-liners about slop.
    """
    if not reviews:
        return 1.0
    retro_rate = _phrase_rate(reviews, MEMORABILITY_PHRASES)
    median_words = median(len(r.text.split()) for r in reviews)
    # 0 at <=20 words, saturates at >=200 words
    length_score = max(0.0, min(1.0, (median_words - 20.0) / 180.0))
    m = 1.0 + 0.6 * min(1.0, 4.0 * retro_rate) + 0.4 * length_score
    return max(1.0, min(2.0, m))


def review_score_multiplier(total_positive: int, total_reviews: int) -> float:
    """R in [0.6, 1.3] from the game's overall Steam review ratio.

    Neutral at 80% positive (roughly the wishlist-typical baseline).
    Smoothed toward 80% with 10 pseudo-reviews so tiny review counts
    can't hit the extremes. Unknown/no reviews stays neutral at 1.0.
    """
    if total_reviews <= 0:
        return 1.0
    ratio = (total_positive + 8.0) / (total_reviews + 10.0)
    return max(0.6, min(1.3, 1.0 + 1.5 * (ratio - 0.8)))


def median_reviewer_hours(reviews: list[Review]) -> float:
    """Fallback H when SteamSpy has no median: median reviewer playtime."""
    played = [r.playtime_minutes for r in reviews if r.playtime_minutes > 0]
    if not played:
        return 0.0
    return median(played) / 60.0


def value_score(
    hours: float,
    e: float,
    m: float,
    t: float,
    price_usd: float,
    max_hours: float | None = None,
    r: float = 1.0,
) -> float:
    """Final score = (H_eff * E * M * T * R) / P."""
    price = max(price_usd, FREE_PRICE_FLOOR)
    return (effective_hours(hours, max_hours) * e * m * t * r) / price
