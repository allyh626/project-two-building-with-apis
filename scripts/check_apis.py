"""Check that CheapShark and IsThereAnyDeal (ITAD) are reachable before building the app.

Usage:
    uv run python scripts/check_apis.py "hollow knight"
    uv run python scripts/check_apis.py            # prompts for a title

Settings come from a .env file at the repo root (see .env.example):
    ITAD_API_KEY   - required for ITAD; if missing, ITAD is skipped
    CONTACT_EMAIL  - optional; added to the User-Agent header

It also checks ITAD's Steam app ID lookup (/games/lookup/v1), which the app uses to match
saved games to ITAD, using the Steam app ID of CheapShark's top match.

Exit code: 0 if every check is OK or SKIPPED, 1 if any check FAILED.

The request helper and error type live in the app's service layer (games/services.py)
and are imported from there. The fetch functions here return plain data and never print;
all printing is in main().
"""

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

# Let the script import the app's service layer when run as `python scripts/check_apis.py`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from games.services import (  # noqa: E402
    ApiError,
    build_headers,
    request_json,
    unexpected_format,
)

CHEAPSHARK_BASE = "https://www.cheapshark.com/api/1.0"
CHEAPSHARK_REDIRECT = "https://www.cheapshark.com/redirect?dealID={deal_id}"
ITAD_BASE = "https://api.isthereanydeal.com"
ITAD_DOCS = "https://docs.isthereanydeal.com/"

COUNTRY = "US"  # ITAD price region. CheapShark is always USD.
MAX_RESULTS = 5


# ---------------------------------------------------------------------------
# CheapShark (no key needed)
# ---------------------------------------------------------------------------


def cheapshark_search(title, headers):
    """Return up to MAX_RESULTS matches: [{"id", "steam_app_id", "title", "cheapest"}]."""
    data = request_json(
        "CheapShark",
        "GET",
        f"{CHEAPSHARK_BASE}/games",
        headers,
        params={"title": title, "limit": MAX_RESULTS},
    )
    return [
        {
            "id": game.get("gameID"),
            "steam_app_id": game.get("steamAppID") or "",
            "title": game.get("external"),
            "cheapest": game.get("cheapest"),
        }
        for game in data[:MAX_RESULTS]
    ]


def cheapshark_store_names(headers):
    """Return {storeID: storeName}."""
    data = request_json("CheapShark", "GET", f"{CHEAPSHARK_BASE}/stores", headers)
    return {store.get("storeID"): store.get("storeName") for store in data}


def cheapshark_prices(game_id, headers):
    """Return {"title", "cheapest_ever", "cheapest_ever_date", "deals": [...]} for one game."""
    data = request_json(
        "CheapShark", "GET", f"{CHEAPSHARK_BASE}/games", headers, params={"id": game_id}
    )
    stores = cheapshark_store_names(headers)
    ever = data.get("cheapestPriceEver") or {}
    deals = [
        {
            "shop": stores.get(deal.get("storeID"), f"Store {deal.get('storeID')}"),
            "price": float(deal.get("price", 0)),
            "regular": float(deal.get("retailPrice", 0)),
            "cut": round(float(deal.get("savings", 0))),
            "currency": "USD",
            "url": CHEAPSHARK_REDIRECT.format(deal_id=deal.get("dealID")),
        }
        for deal in data.get("deals", [])
    ]
    deals.sort(key=lambda d: d["price"])
    return {
        "title": (data.get("info") or {}).get("title"),
        "cheapest_ever": ever.get("price"),
        "cheapest_ever_date": ever.get("date"),  # Unix timestamp
        "deals": deals[:MAX_RESULTS],
    }


# ---------------------------------------------------------------------------
# IsThereAnyDeal (API key required)
# ---------------------------------------------------------------------------


def itad_search(title, api_key, headers):
    """Return up to MAX_RESULTS matches: [{"id", "title", "type"}]."""
    data = request_json(
        "ITAD",
        "GET",
        f"{ITAD_BASE}/games/search/v1",
        headers,
        params={"title": title, "results": MAX_RESULTS, "key": api_key},
    )
    return [
        {"id": game.get("id"), "title": game.get("title"), "type": game.get("type")}
        for game in data[:MAX_RESULTS]
    ]


def itad_lookup_by_steam_app_id(steam_app_id, api_key, headers):
    """Return {"id", "slug", "title", "type"} for the ITAD game with this Steam app ID,
    or None when ITAD has no match (it answers {"found": false})."""
    data = request_json(
        "ITAD",
        "GET",
        f"{ITAD_BASE}/games/lookup/v1",
        headers,
        params={"appid": steam_app_id, "key": api_key},
    )
    if not data.get("found"):
        return None
    game = data.get("game") or {}
    return {key: game.get(key) for key in ("id", "slug", "title", "type")}


def itad_prices(game_id, api_key, headers):
    """Return {"history_low", "history_low_currency", "deals": [...]} for one game."""
    data = request_json(
        "ITAD",
        "POST",
        f"{ITAD_BASE}/games/prices/v3",
        headers,
        params={"key": api_key, "country": COUNTRY},
        json_body=[game_id],
    )
    entry = data[0] if data else {}
    low = ((entry.get("historyLow") or {}).get("all")) or {}
    deals = []
    for deal in entry.get("deals", []):
        price = deal.get("price") or {}
        regular = deal.get("regular") or {}
        deals.append(
            {
                "shop": (deal.get("shop") or {}).get("name", "Unknown shop"),
                "price": float(price.get("amount", 0)),
                "regular": float(regular.get("amount", 0)),
                "cut": deal.get("cut", 0),
                "currency": price.get("currency", "?"),
                "url": deal.get("url", ""),
            }
        )
    deals.sort(key=lambda d: d["price"])
    return {
        "history_low": low.get("amount"),
        "history_low_currency": low.get("currency"),
        "deals": deals[:MAX_RESULTS],
    }


# ---------------------------------------------------------------------------
# Output (the only place that prints)
# ---------------------------------------------------------------------------


def print_deals(deals):
    if not deals:
        print("  No current deals listed for this game.")
        return
    for deal in deals:
        print(
            f"  {deal['shop'][:20]:<20} {deal['price']:>7.2f} {deal['currency']}"
            f"  (was {deal['regular']:.2f}, -{deal['cut']}%)  {deal['url']}"
        )


def run_cheapshark_search(title, headers):
    """Print CheapShark search results. Return the top match, or None when there are none."""
    print(f'\n=== CheapShark: searching for "{title}" ===')
    matches = cheapshark_search(title, headers)
    if not matches:
        print(f'No games found for "{title}". Check the spelling or try a shorter title.')
        return None
    for i, game in enumerate(matches, start=1):
        steam = f", Steam app {game['steam_app_id']}" if game["steam_app_id"] else ""
        print(f" {i}. {game['title']} (gameID {game['id']}{steam}) - cheapest ${game['cheapest']}")
    return matches[0]


def run_cheapshark_prices(game, headers):
    details = cheapshark_prices(game["id"], headers)
    print(f"\nPrices for #1, {details['title']}:")
    if details["cheapest_ever"]:
        date = ""
        if details["cheapest_ever_date"]:
            lowest_at = datetime.fromtimestamp(details["cheapest_ever_date"], tz=UTC)
            date = lowest_at.strftime(" on %Y-%m-%d")
        print(f"  Cheapest ever: ${details['cheapest_ever']}{date}")
    print_deals(details["deals"])
    return "OK"


def run_itad(title, api_key, headers):
    print(f'\n=== IsThereAnyDeal: searching for "{title}" ===')
    matches = itad_search(title, api_key, headers)
    if not matches:
        print(f'No games found for "{title}". Check the spelling or try a shorter title.')
        return "OK (no results)"
    for i, game in enumerate(matches, start=1):
        print(f" {i}. {game['title']} ({game['type']}, id {game['id']})")

    details = itad_prices(matches[0]["id"], api_key, headers)
    print(f"\nPrices for #1, {matches[0]['title']} ({COUNTRY}):")
    if details["history_low"] is not None:
        print(f"  Historical low: {details['history_low']} {details['history_low_currency']}")
    print_deals(details["deals"])
    print("  Price data from IsThereAnyDeal.com")
    return "OK"


def run_itad_lookup(game, api_key, headers):
    print(f'\n=== IsThereAnyDeal: Steam app ID lookup for "{game["title"]}" ===')
    match = itad_lookup_by_steam_app_id(game["steam_app_id"], api_key, headers)
    if match is None:
        print(f"ITAD has no game for Steam app ID {game['steam_app_id']}.")
        return "OK (no match)"
    print(
        f"  Steam app {game['steam_app_id']} -> {match['title']}"
        f" ({match['type']}, id {match['id']}, slug {match['slug']})"
    )
    print("  Game data from IsThereAnyDeal.com")
    return "OK"


# A response that parses as JSON but isn't shaped as expected surfaces as one of these.
SHAPE_ERRORS = (AttributeError, IndexError, KeyError, TypeError, ValueError)


def report_error(provider, exc):
    """Print why a check failed: the ApiError message, or the unexpected-format message."""
    if not isinstance(exc, ApiError):
        exc = unexpected_format(provider)
    print(f"ERROR: {exc}" + (f" Reason: {exc.detail}" if exc.detail else ""))
    if provider == "ITAD" and exc.status in (401, 403):
        print(
            "  Your ITAD_API_KEY may be wrong, or this endpoint may need approval."
            f" Check your app at {ITAD_DOCS}"
        )


def get_title(cli_title):
    title = cli_title if cli_title is not None else input("Game title to search: ")
    # Also strip "﻿", the invisible byte-order mark PowerShell adds to piped input.
    return title.strip().strip("﻿").strip()


def main():
    parser = argparse.ArgumentParser(
        description="Check that CheapShark and IsThereAnyDeal are reachable."
    )
    parser.add_argument("title", nargs="?", help="game title to search for")
    args = parser.parse_args()

    try:
        title = get_title(args.title)
    except EOFError, KeyboardInterrupt:
        print("\nNo title entered. Exiting.")
        return 1
    if not title:
        print(
            'Please enter a game title, e.g.: uv run python scripts/check_apis.py "hollow knight"'
        )
        return 1

    load_dotenv()
    api_key = os.getenv("ITAD_API_KEY", "").strip()
    headers = build_headers(os.getenv("CONTACT_EMAIL", "").strip())

    results = {}
    top_match = None
    try:
        # Keep the top match even if the price check after it fails: the ITAD lookup uses it.
        top_match = run_cheapshark_search(title, headers)
        results["CheapShark"] = (
            run_cheapshark_prices(top_match, headers) if top_match else "OK (no results)"
        )
    except (ApiError, *SHAPE_ERRORS) as exc:
        report_error("CheapShark", exc)
        results["CheapShark"] = "FAILED"

    if not api_key:
        print(
            "\n=== IsThereAnyDeal ===\nSkipped: no ITAD_API_KEY in .env."
            f" Register an app to get one: {ITAD_DOCS}"
        )
        results["ITAD"] = "SKIPPED (no key)"
        results["ITAD lookup"] = "SKIPPED (no key)"
    else:
        try:
            results["ITAD"] = run_itad(title, api_key, headers)
        except (ApiError, *SHAPE_ERRORS) as exc:
            report_error("ITAD", exc)
            results["ITAD"] = "FAILED"

        if top_match is None or not top_match["steam_app_id"]:
            reason = "no CheapShark match" if top_match is None else "no Steam app ID"
            print(f"\n=== IsThereAnyDeal: Steam app ID lookup ===\nSkipped: {reason}.")
            results["ITAD lookup"] = f"SKIPPED ({reason})"
        else:
            try:
                results["ITAD lookup"] = run_itad_lookup(top_match, api_key, headers)
            except (ApiError, *SHAPE_ERRORS) as exc:
                report_error("ITAD", exc)
                results["ITAD lookup"] = "FAILED"

    print("\n=== Summary ===")
    for provider, status in results.items():
        print(f"  {provider:<12} {status}")
    return 1 if "FAILED" in results.values() else 0


if __name__ == "__main__":
    sys.exit(main())
