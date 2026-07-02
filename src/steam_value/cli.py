"""Command-line interface: `calibrate` and `rank`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from steam_value import scoring, steam_api, taste
from steam_value.output import render_csv, render_json, render_table


def _status(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# Piped or pasted input can carry a BOM - either as U+FEFF or, when
# stdin is decoded as cp1252, as the mojibake bytes EF BB BF. Left in,
# it silently corrupts the search URL.
_BOM_JUNK = (chr(0xFEFF), chr(0xEF) + chr(0xBB) + chr(0xBF), chr(0x200B))


def _ask(prompt: str) -> str:
    try:
        text = input(prompt)
    except EOFError:
        return ""
    for junk in _BOM_JUNK:
        text = text.replace(junk, "")
    return text.strip()


# ---------------------------------------------------------------- calibrate


def cmd_calibrate(args: argparse.Namespace) -> int:
    """Interactively rate games you've played, then fit taste weights."""
    ratings = taste.load_ratings(args.ratings)
    rated_ids = {g["appid"] for g in ratings}
    print(
        "Rate 10-15 games you've played, 0-10 (5 = fair deal).\n"
        f"Loaded {len(ratings)} existing rating(s). "
        "Enter a game name to search, blank to finish.\n"
    )
    while True:
        term = _ask("Search game (blank to finish): ")
        if not term:
            break
        results = steam_api.search_store(term)[:8]
        if not results:
            print("  No results, try another spelling.")
            continue
        for i, r in enumerate(results, 1):
            print(f"  {i}. {r['name']} ({r['appid']})")
        choice = _ask("Pick number (blank to skip): ")
        if not choice.isdigit() or not 1 <= int(choice) <= len(results):
            continue
        picked = results[int(choice) - 1]
        if picked["appid"] in rated_ids:
            print("  Already rated; re-rating will replace it.")
        spy = steam_api.fetch_steamspy(picked["appid"])
        if spy is None or not spy.tags:
            print("  SteamSpy has no tags for this one, can't use it for taste.")
            continue
        raw = _ask(f"Your rating for {picked['name']} (0-10): ")
        try:
            rating = float(raw)
        except ValueError:
            print("  Not a number, skipping.")
            continue
        if not 0 <= rating <= 10:
            print("  Must be 0-10, skipping.")
            continue
        ratings = [g for g in ratings if g["appid"] != picked["appid"]]
        ratings.append(
            {
                "appid": picked["appid"],
                "name": picked["name"],
                "rating": rating,
                "tags": spy.tags[: taste.TAGS_PER_GAME],
            }
        )
        rated_ids.add(picked["appid"])
        taste.save_ratings(ratings, args.ratings)
        print(f"  Saved ({len(ratings)} total).\n")

    if len(ratings) < 2:
        print("Need at least 2 rated games to fit taste weights; nothing fitted.")
        return 1

    weights = taste.fit_taste_weights(ratings)
    taste.save_weights(weights, args.weights)
    print(f"\nFitted taste weights from {len(ratings)} games "
          f"({len(weights['tags'])} tags kept, intercept "
          f"{weights['intercept']:.2f}).")
    ranked_tags = sorted(weights["tags"].items(), key=lambda kv: -kv[1])
    if ranked_tags:
        print("\nYour top tags:")
        for tag, w in ranked_tags[:8]:
            print(f"  {tag:24s} {w:+.2f}")
        print("\nYour bottom tags:")
        for tag, w in ranked_tags[-8:][::-1]:
            print(f"  {tag:24s} {w:+.2f}")
    return 0


# --------------------------------------------------------------------- rank


def score_app(
    appid: int,
    weights: dict | None,
    max_hours: float | None = None,
) -> dict | None:
    """Score one wishlist app; None (with a stderr note) when unscorable."""
    details = steam_api.fetch_appdetails(appid)
    if details is None:
        _status(f"  skip {appid}: no store data (delisted or region-locked)")
        return None
    if details.coming_soon:
        _status(f"  skip {details.name}: unreleased")
        return None
    if details.price_usd is None and not details.is_free:
        _status(f"  skip {details.name}: no US price")
        return None
    price = scoring.FREE_PRICE_FLOOR if details.is_free else details.price_usd

    spy = steam_api.fetch_steamspy(appid)
    reviews = steam_api.fetch_reviews(appid)

    hours = spy.median_forever_hours if spy else 0.0
    if hours <= 0:
        hours = scoring.median_reviewer_hours(reviews)
    if hours <= 0:
        _status(f"  skip {details.name}: no playtime data")
        return None

    e = scoring.engagement_multiplier(reviews)
    m = scoring.memorability_multiplier(reviews)
    t = taste.taste_multiplier(spy.tags if spy else [], weights)
    r = scoring.review_score_multiplier(*steam_api.fetch_review_summary(appid))
    score = scoring.value_score(hours, e, m, t, price, max_hours, r)
    return {
        "appid": appid,
        "name": details.name,
        "score": score,
        "h_eff": scoring.effective_hours(hours, max_hours),
        "r": r,
        "hours": hours,
        "e": e,
        "m": m,
        "t": t,
        "price": max(price, scoring.FREE_PRICE_FLOOR),
        "discount_percent": details.discount_percent,
    }


def cmd_rank(args: argparse.Namespace) -> int:
    steamid = steam_api.resolve_steamid(args.steamid)
    if steamid is None:
        _status(f"Could not resolve '{args.steamid}' to a steamid64.")
        return 1
    weights = taste.load_weights(args.weights)
    if weights is None:
        _status("No taste_weights.json found - run `steam-value calibrate` "
                "first, or continue with neutral taste (T=1.0).")

    appids = steam_api.fetch_wishlist(steamid)
    if appids is None:
        _status(f"Could not read wishlist for {steamid}. "
                "Is the profile's wishlist public?")
        return 1
    if not appids:
        _status("Wishlist is empty.")
        return 0
    _status(f"Scoring {len(appids)} wishlist games for {steamid} "
            "(first run is slow; responses are cached for 3 days)...")

    results = []
    for i, appid in enumerate(appids, 1):
        _status(f"[{i}/{len(appids)}] app {appid}")
        row = score_app(appid, weights, max_hours=args.max_hours)
        if row:
            results.append(row)
    results.sort(key=lambda r: -r["score"])
    if args.top:
        results = results[: args.top]

    if not results:
        _status("Nothing scorable on this wishlist.")
        return 0
    if args.json:
        print(render_json(results))
    elif args.csv:
        print(render_csv(results))
    else:
        print(render_table(results, no_color=args.no_color))
        print("\nScore 1.0 = fair deal at $1 per ordinary hour of play. "
              ">= 3.0 = strong buy.")
    return 0


# --------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="steam-value",
        description="Rank your Steam wishlist by predicted value per dollar.",
    )
    parser.add_argument("--ratings", type=Path, default=taste.RATINGS_FILE,
                        help="path to ratings JSON (default: my_ratings.json)")
    parser.add_argument("--weights", type=Path, default=taste.WEIGHTS_FILE,
                        help="path to taste weights JSON (default: taste_weights.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("calibrate", help="rate games you've played and fit taste weights")

    p_rank = sub.add_parser("rank", help="score and rank a public wishlist")
    p_rank.add_argument("steamid",
                        help="steamid64, steamcommunity profile URL, or vanity name")
    p_rank.add_argument("--top", type=int, metavar="N", default=None,
                        help="only show the top N games")
    p_rank.add_argument("--max-hours", type=float, metavar="N", default=None,
                        help="ignore playtime beyond N hours - hours you'd "
                             "never actually play earn no credit")
    fmt = p_rank.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="output JSON")
    fmt.add_argument("--csv", action="store_true", help="output CSV")
    p_rank.add_argument("--no-color", action="store_true",
                        help="disable ANSI colors in the table")

    args = parser.parse_args(argv)
    if args.command == "calibrate":
        return cmd_calibrate(args)
    return cmd_rank(args)


if __name__ == "__main__":
    raise SystemExit(main())
