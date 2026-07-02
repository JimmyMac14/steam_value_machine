"""Personal taste model T: ridge regression of your ratings against tags.

You rate 10-15 games you've played on a 0-10 scale (5 = fair deal).
Each rated game contributes its top-12 Steam tags as binary features;
only tags appearing in at least 2 rated games are kept. T for a new
game = predicted rating / 5, clamped to [0.4, 2.0].
"""

from __future__ import annotations

import json
from pathlib import Path

TAGS_PER_GAME = 12
MIN_TAG_OCCURRENCES = 2
RIDGE_LAMBDA = 1.0
NEUTRAL_RATING = 5.0
T_MIN, T_MAX = 0.4, 2.0

RATINGS_FILE = Path("my_ratings.json")
WEIGHTS_FILE = Path("taste_weights.json")


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve A x = b by Gaussian elimination with partial pivoting."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[pivot][col]) < 1e-12:
            raise ValueError("singular system in ridge fit")
        m[col], m[pivot] = m[pivot], m[col]
        for row in range(col + 1, n):
            factor = m[row][col] / m[col][col]
            for k in range(col, n + 1):
                m[row][k] -= factor * m[col][k]
    x = [0.0] * n
    for row in range(n - 1, -1, -1):
        x[row] = (m[row][n] - sum(m[row][k] * x[k] for k in range(row + 1, n))) / m[row][row]
    return x


def fit_taste_weights(
    rated_games: list[dict],
    lam: float = RIDGE_LAMBDA,
) -> dict:
    """Fit ridge weights from rated games.

    Each rated game is {"name": ..., "rating": 0-10, "tags": [top tags]}.
    Returns {"intercept": float, "tags": {tag: weight}}. Only tags seen
    in >= MIN_TAG_OCCURRENCES rated games become features; the intercept
    is not regularized so the model can center on your average rating.
    """
    tag_counts: dict[str, int] = {}
    for game in rated_games:
        for tag in set(game["tags"][:TAGS_PER_GAME]):
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    kept = sorted(t for t, c in tag_counts.items() if c >= MIN_TAG_OCCURRENCES)
    if not rated_games:
        return {"intercept": NEUTRAL_RATING, "tags": {}}

    n_features = 1 + len(kept)  # intercept + tags
    rows = []
    y = []
    for game in rated_games:
        tags = set(game["tags"][:TAGS_PER_GAME])
        rows.append([1.0] + [1.0 if t in tags else 0.0 for t in kept])
        y.append(float(game["rating"]))

    # A = X^T X + lam * I (intercept unregularized), b = X^T y
    a = [
        [sum(row[i] * row[j] for row in rows) for j in range(n_features)]
        for i in range(n_features)
    ]
    for i in range(1, n_features):
        a[i][i] += lam
    b = [sum(rows[r][i] * y[r] for r in range(len(rows))) for i in range(n_features)]
    weights = _solve(a, b)
    return {
        "intercept": weights[0],
        "tags": {tag: weights[i + 1] for i, tag in enumerate(kept)},
    }


def predict_rating(tags: list[str], weights: dict) -> float:
    """Predicted 0-10 rating for a game from its top tags."""
    tag_weights = weights.get("tags", {})
    pred = weights.get("intercept", NEUTRAL_RATING)
    for tag in set(tags[:TAGS_PER_GAME]):
        pred += tag_weights.get(tag, 0.0)
    return max(0.0, min(10.0, pred))


def taste_multiplier(tags: list[str], weights: dict | None) -> float:
    """T in [0.4, 2.0]: predicted rating / 5. Neutral 1.0 with no model."""
    if not weights:
        return 1.0
    t = predict_rating(tags, weights) / NEUTRAL_RATING
    return max(T_MIN, min(T_MAX, t))


def load_ratings(path: Path = RATINGS_FILE) -> list[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_ratings(ratings: list[dict], path: Path = RATINGS_FILE) -> None:
    path.write_text(json.dumps(ratings, indent=2), encoding="utf-8")


def load_weights(path: Path = WEIGHTS_FILE) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_weights(weights: dict, path: Path = WEIGHTS_FILE) -> None:
    path.write_text(json.dumps(weights, indent=2), encoding="utf-8")
