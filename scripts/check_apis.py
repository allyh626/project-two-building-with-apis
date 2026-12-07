"""Check that CheapShark and IsThereAnyDeal (ITAD) are reachable before building the app.

Usage:
    uv run python scripts/check_apis.py "hollow knight"
    uv run python scripts/check_apis.py            # prompts for a title

Settings come from a .env file at the repo root (see .env.example):
    ITAD_API_KEY   - required for ITAD; if missing, ITAD is skipped
    CONTACT_EMAIL  - optional; added to the User-Agent header

Exit code: 0 if every provider is OK or SKIPPED, 1 if any provider FAILED.

The fetch functions return plain data and never print, so they can be moved
into the Django app (for example a services.py) later. All printing is in main().
"""

import argparse
import os
import sys
from datetime import UTC, datetime

import requests
from dotenv import load_dotenv

CHEAPSHARK_BASE = "https://www.cheapshark.com/api/1.0"
CHEAPSHARK_REDIRECT = "https://www.cheapshark.com/redirect?dealID={deal_id}"
ITAD_BASE = "https://api.isthereanydeal.com"
ITAD_DOCS = "https://docs.isthereanydeal.com/"

COUNTRY = "US"  # ITAD price region. CheapShark is always USD.
TIMEOUT_SECONDS = 10
MAX_RESULTS = 5
APP_NAME = "cidm3312-game-tracker/0.1"


class ApiError(Exception):
    """A request failed. The message is meant to be shown to the user as-is."""


# ---------------------------------------------------------------------------
# Shared request helper
# ---------------------------------------------------------------------------

def build_headers(contact_email):
    user_agent = f"{APP_NAME} ({contact_email})" if contact_email else APP_NAME
    return {"User-Agent": user_agent, "Accept": "application/json"}


def request_json(provider, method, url, headers, params=None, json_body=None):
    """Send one request and return the parsed JSON, or raise ApiError with a useful message."""
    try:
        response = requests.request(
            method, url, headers=headers, params=params, json=json_body, timeout=TIMEOUT_SECONDS
        )
    except requests.exceptions.Timeout as exc:
        raise ApiError(
            f"{provider} did not respond within {TIMEOUT_SECONDS}s. Try again shortly."
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        raise ApiError(
            f"Could not connect to {provider}. Check your internet connection."
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise ApiError(f"Request to {provider} failed: {exc}") from exc

    status = response.status_code
    if status in (401, 403):
        hint = ""
        if provider == "ITAD":
            hint = (
                " Your ITAD_API_KEY may be wrong, or this endpoint may need approval."
                f" Check your app at {ITAD_DOCS}"
            )
        raise ApiError(f"{provider} refused the request ({status}).{hint}{describe_body(response)}")
    if status == 429:
        wait = response.headers.get("Retry-After")
        when = f"in {wait}s" if wait else "in a few minutes"
        raise ApiError(f"{provider} rate-limited us (429). Try again {when}.")
    if status >= 500:
        raise ApiError(
            f"{provider} had a server error ({status}). It's on their end; try again later."
        )
    if status >= 400:
        raise ApiError(f"{provider} rejected the request ({status}).{describe_body(response)}")

    try:
        return response.json()
    except ValueError as exc:
        raise ApiError(
            f"{provider} sent a response that isn't valid JSON (status {status})."
        ) from exc


def describe_body(response):
    """Pull a short error reason out of an error response, if there is one."""
    try:
        body = response.json()
    except ValueError:
        text = response.text.strip()
        return f" Response: {text[:150]}" if text else ""
    if isinstance(body, dict):
        for key in ("details", "reason_phrase", "error", "message"):
            if body.get(key):
                return f" Reason: {body[key]}"
    return ""


# ---------------------------------------------------------------------------
# CheapShark (no key needed)
# ---------------------------------------------------------------------------

def cheapshark_search(title, headers):
    """Return up to MAX_RESULTS matches: [{"id", "title", "cheapest"}]."""
    data = request_json(
        "CheapShark", "GET", f"{CHEAPSHARK_BASE}/games",
        headers, params={"title": title, "limit": MAX_RESULTS},
    )
    return [
        {"id": game.get("gameID"), "title": game.get("external"), "cheapest": game.get("cheapest")}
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
        "ITAD", "GET", f"{ITAD_BASE}/games/search/v1",
        headers, params={"title": title, "results": MAX_RESULTS, "key": api_key},
    )
    return [
        {"id": game.get("id"), "title": game.get("title"), "type": game.get("type")}
        for game in data[:MAX_RESULTS]
    ]


def itad_prices(game_id, api_key, headers):
    """Return {"history_low", "history_low_currency", "deals": [...]} for one game."""
    data = request_json(
        "ITAD", "POST", f"{ITAD_BASE}/games/prices/v3",
        headers, params={"key": api_key, "country": COUNTRY}, json_body=[game_id],
    )
    entry = data[0] if data else {}
    low = ((entry.get("historyLow") or {}).get("all")) or {}
    deals = []
    for deal in entry.get("deals", []):
        price = deal.get("price") or {}
        regular = deal.get("regular") or {}
        deals.append({
            "shop": (deal.get("shop") or {}).get("name", "Unknown shop"),
            "price": float(price.get("amount", 0)),
            "regular": float(regular.get("amount", 0)),
            "cut": deal.get("cut", 0),
            "currency": price.get("currency", "?"),
            "url": deal.get("url", ""),
        })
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


def run_cheapshark(title, headers):
    print(f'\n=== CheapShark: searching for "{title}" ===')
    matches = cheapshark_search(title, headers)
    if not matches:
        print(f'No games found for "{title}". Check the spelling or try a shorter title.')
        return "OK (no results)"
    for i, game in enumerate(matches, start=1):
        print(f" {i}. {game['title']} (gameID {game['id']}) - cheapest ${game['cheapest']}")

    details = cheapshark_prices(matches[0]["id"], headers)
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
    except (EOFError, KeyboardInterrupt):
        print("\nNo title entered. Exiting.")
        return 1
    if not title:
        print(
            "Please enter a game title, e.g.: "
            'uv run python scripts/check_apis.py "hollow knight"'
        )
        return 1

    load_dotenv()
    api_key = os.getenv("ITAD_API_KEY", "").strip()
    headers = build_headers(os.getenv("CONTACT_EMAIL", "").strip())

    results = {}
    try:
        results["CheapShark"] = run_cheapshark(title, headers)
    except ApiError as exc:
        print(f"ERROR: {exc}")
        results["CheapShark"] = "FAILED"

    if not api_key:
        print(
            "\n=== IsThereAnyDeal ===\nSkipped: no ITAD_API_KEY in .env."
            f" Register an app to get one: {ITAD_DOCS}"
        )
        results["ITAD"] = "SKIPPED (no key)"
    else:
        try:
            results["ITAD"] = run_itad(title, api_key, headers)
        except ApiError as exc:
            print(f"ERROR: {exc}")
            results["ITAD"] = "FAILED"

    print("\n=== Summary ===")
    for provider, status in results.items():
        print(f"  {provider:<11} {status}")
    return 1 if "FAILED" in results.values() else 0


if __name__ == "__main__":
    sys.exit(main())
