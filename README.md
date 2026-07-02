# Steam Value Machine

Ranks your Steam wishlist by **predicted value per dollar**, so you know
what's actually worth buying — especially during sales.

Each game gets a score:

```
Score = (H_eff × E × M × T × R) / P
```

**Score 1.0 = a fair deal at $1 per ordinary hour of play.** Higher is
better; ≥ 3.0 is a strong buy. Because price is the denominator, a half-price
sale literally doubles a game's score — the same tool is a sale evaluator.

| Component | Range | What it measures |
| --- | --- | --- |
| **H_eff** | 0–120 h | Predicted hours (SteamSpy median, falling back to the median of reviewer playtimes) with diminishing returns: full credit to 25 h, 50% credit 25–100 h, 25% after. Punishes bloat and stops infinite grind games from dominating. |
| **E** | 0.5–3.0 | Engagement: how intense each hour is. Rate of "couldn't put it down" / "one more run" phrases in reviews, plus positive ratio, minus a bounce-rate penalty (reviewers who quit under an hour). |
| **M** | 1.0–2.0 | Memorability: whether the game keeps paying off after you stop. Retrospective review language ("masterpiece", "months later") plus median review length as an effort proxy. |
| **T** | 0.4–2.0 | Personal taste: ridge regression of *your* 0–10 ratings against each game's top Steam tags. T = predicted rating / 5. Neutral 1.0 until you calibrate. |
| **R** | 0.6–1.3 | Overall Steam review score: the game's all-time positive ratio, neutral at 80%, smoothed so tiny review counts can't hit the extremes. |
| **P** | ≥ $0.99 | Current US price from the Steam store. Free games use a $0.99 floor. |

## Setup

Requires Python 3.10+.

```sh
python -m venv .venv
.venv\Scripts\activate        # Windows (`source .venv/bin/activate` elsewhere)
pip install -e .
```

Your Steam **wishlist must be public**: Steam → Profile → Edit Profile →
Privacy Settings → Game details → Public.

## Usage

### 1. Calibrate your taste (once, ~5 minutes)

```sh
steam-value calibrate
```

Search for 10–15 games you've played (exact titles match best) and rate
them 0–10, where **5 = fair deal**. This fits `taste_weights.json` from
your ratings and prints your top/bottom tags as a sanity check. Skip this
step and every game just gets neutral taste (T = 1.0).

### 2. Rank your wishlist

```sh
steam-value rank 76561198000000000        # steamid64
steam-value rank https://steamcommunity.com/id/yourname/   # or profile URL
```

Prints a ranked table with the per-component breakdown. Unpriced,
unreleased, and delisted games are skipped (noted on stderr).

Options:

```
--top N        only show the top N games
--max-hours N  ignore playtime beyond N hours (hours you'd never
               actually play earn no credit; try 20-40 if long games
               feel repetitive to you)
--json         machine-readable JSON instead of the table
--csv          CSV instead of the table
--no-color     plain table (also respects NO_COLOR)
```

The first run is slow — Steam throttles bursts, so requests are spaced
~1.5 s apart. Responses are cached in `.svm_cache/` for 3 days, so
re-runs are fast.

## Data sources

All keyless, public endpoints:

- Wishlist: `api.steampowered.com/IWishlistService/GetWishlist/v1`
- Price/name: `store.steampowered.com/api/appdetails`
- Tags + median playtime: `steamspy.com/api.php`
- Reviews (top 100, English): `store.steampowered.com/appreviews`
- Name search: `store.steampowered.com/api/storesearch`

Field note: SteamSpy's `median_forever` is 0 for most games since Steam's
2018 privacy changes, so the reviewer-playtime fallback is the usual
hours source in practice.

## Development

```sh
pip install -e ".[dev]"
pytest
```

The scoring math (`scoring.py`), taste regression (`taste.py`), and their
tests are pure functions with no network access, so scoring changes are
safe to refactor against the test suite.

## Files it writes

| File | What | Committed? |
| --- | --- | --- |
| `.svm_cache/` | API response cache (3-day TTL) | no |
| `my_ratings.json` | your calibration ratings | no |
| `taste_weights.json` | fitted taste model | no |
