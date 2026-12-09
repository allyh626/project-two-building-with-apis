"""Provider service layer: the only code that talks to CheapShark and IsThereAnyDeal.

Pages and (later) the API call these functions. They return plain data or raise ApiError,
whose message is written for the user and can be shown as-is.
"""

import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

CHEAPSHARK_BASE = "https://www.cheapshark.com/api/1.0"
TIMEOUT_SECONDS = 10
APP_NAME = "GameWish/0.1"
SEARCH_LIMIT = 20


class ApiError(Exception):
    """A provider request failed. The message is meant to be shown to the user as-is.

    `status` is the HTTP status code when the provider answered with an error, else None.
    `detail` is the provider's own short reason from the error body, for logs and the
    access-check script. It is never shown to app users.
    """

    def __init__(self, message, *, status=None, detail=""):
        super().__init__(message)
        self.status = status
        self.detail = detail


class NotListed(ApiError):
    """CheapShark answered, but doesn't list the game (or has no deals for it). Unlike other
    failures, trying again won't help: the ID itself is the problem."""

    def __init__(self, *, status=None, detail=""):
        super().__init__("CheapShark no longer lists this game.", status=status, detail=detail)


def build_headers(contact_email=""):
    user_agent = f"{APP_NAME} ({contact_email})" if contact_email else APP_NAME
    return {"User-Agent": user_agent, "Accept": "application/json"}


def unexpected_format(provider):
    return ApiError(f"{provider} sent data in an unexpected format. Try again later.")


def safe_image_url(url):
    """Keep a provider image URL only if it is plain https, so it can go straight into <img src>."""
    return url if isinstance(url, str) and url.startswith("https://") else ""


def describe_wait(retry_after):
    """Turn a Retry-After header into 'in 30 seconds' / 'in 3 minutes' / 'in a few minutes'."""
    if retry_after and retry_after.strip().isdigit():
        seconds = int(retry_after.strip())
        if seconds == 0:
            return "in a moment"
        if seconds < 120:
            return f"in {seconds} second{'' if seconds == 1 else 's'}"
        return f"in {-(-seconds // 60)} minutes"
    # Missing, or an HTTP date: don't guess the exact time.
    return "in a few minutes"


def error_reason(response):
    """Pull a short reason out of an error response, if there is one."""
    try:
        body = response.json()
    except ValueError:
        return response.text.strip()[:150]
    if isinstance(body, dict):
        for key in ("details", "reason_phrase", "error", "message"):
            if body.get(key):
                return str(body[key])[:150]
    return ""


def request_json(
    provider, method, url, headers=None, params=None, json_body=None, timeout=TIMEOUT_SECONDS
):
    """Send one request and return the parsed JSON, or raise ApiError with a useful message."""
    if headers is None:
        headers = build_headers(settings.CONTACT_EMAIL)
    try:
        response = requests.request(
            method, url, headers=headers, params=params, json=json_body, timeout=timeout
        )
    except requests.exceptions.Timeout as exc:
        raise ApiError(
            f"{provider} took too long to respond (over {timeout} seconds). Try again in a moment."
        ) from exc
    except requests.exceptions.SSLError as exc:
        # SSLError is a kind of ConnectionError, but the user's internet is probably fine.
        raise ApiError(
            f"Couldn't make a secure connection to {provider}. Try again later."
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        raise ApiError(
            f"Couldn't connect to {provider}. Check your internet connection and try again."
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise ApiError(f"The request to {provider} failed. Try again later.") from exc

    status = response.status_code
    if status >= 400:
        detail = error_reason(response)
        if status == 429:
            wait = describe_wait(response.headers.get("Retry-After"))
            message = f"{provider} is getting too many requests right now. Try again {wait}."
        elif status >= 500:
            message = f"{provider} is having problems on its end (error {status}). Try again later."
        else:
            message = f"{provider} rejected the request (error {status})."
        raise ApiError(message, status=status, detail=detail)

    try:
        return response.json()
    except ValueError as exc:
        raise ApiError(
            f"{provider} sent a response that couldn't be read. Try again later."
        ) from exc


def search_games(title):
    """Search CheapShark by title: [{"id", "steam_app_id", "title", "thumbnail", "cheapest",
    "deal_id"}], at most SEARCH_LIMIT results. A result that can't be used is logged and
    skipped; ApiError is raised only when none of them can be."""
    data = request_json(
        "CheapShark",
        "GET",
        f"{CHEAPSHARK_BASE}/games",
        params={"title": title, "limit": SEARCH_LIMIT},
    )
    if not isinstance(data, list):
        raise unexpected_format("CheapShark")
    results = []
    for game in data:
        try:
            results.append(parse_search_result(game))
        except KeyError, TypeError, ValueError, AttributeError, InvalidOperation:
            # Skip one bad result rather than hide all the good ones.
            logger.warning("Skipping unusable CheapShark search result: %r", game)
    if data and not results:
        raise unexpected_format("CheapShark")
    return results


def parse_search_result(game):
    """Turn one CheapShark search result into plain data. Raises ValueError (or KeyError /
    TypeError) when a field the app relies on is missing or not usable."""
    title = game["external"]
    if not isinstance(title, str) or not title.strip():
        raise ValueError("missing title")
    cheapest = Decimal(game["cheapest"])
    if not cheapest.is_finite() or cheapest < 0:
        raise ValueError("bad price")
    return {
        "id": str(game["gameID"]),
        "steam_app_id": str(game.get("steamAppID") or ""),
        "title": title.strip(),
        "thumbnail": safe_image_url(game.get("thumb")),
        "cheapest": cheapest,
        "deal_id": str(game.get("cheapestDealID") or ""),
    }


def lookup_game(game_id):
    """Fetch one game from CheapShark by its game ID, for saving it.

    Returns {"id", "steam_app_id", "title", "thumbnail", "cheapest": {"price", "retail_price",
    "store_id", "deal_id"}}, where "cheapest" is the cheapest current deal across stores.
    """
    try:
        data = request_json("CheapShark", "GET", f"{CHEAPSHARK_BASE}/games", params={"id": game_id})
    except ApiError as exc:
        if exc.status == 404:
            raise NotListed(status=exc.status, detail=exc.detail) from exc
        raise
    if data == []:
        # Unknown IDs normally get a 404 with this body; treat a 200 the same way.
        raise NotListed(detail="empty response")
    if not isinstance(data, dict):
        raise unexpected_format("CheapShark")
    if data.get("deals") == []:
        raise NotListed(detail="no deals")
    try:
        return parse_game_lookup(game_id, data)
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation) as exc:
        raise unexpected_format("CheapShark") from exc


LOOKUP_BATCH_SIZE = 25  # CheapShark's limit for one multi-game lookup.


def lookup_games(game_ids):
    """Fetch up to LOOKUP_BATCH_SIZE games from CheapShark in one request, for refreshing them.

    Returns {game_id: details or None}, with details shaped like lookup_game's. A game that
    CheapShark no longer lists (left out of the response, or with no deals) or whose data can't
    be used maps to None, so one bad game never hides the others. Raises ApiError when the
    request itself fails.
    """
    game_ids = [str(game_id) for game_id in game_ids]
    if not 0 < len(game_ids) <= LOOKUP_BATCH_SIZE:
        raise ValueError(f"lookup_games takes 1 to {LOOKUP_BATCH_SIZE} IDs")
    try:
        data = request_json(
            "CheapShark", "GET", f"{CHEAPSHARK_BASE}/games", params={"ids": ",".join(game_ids)}
        )
    except ApiError as exc:
        # When none of the IDs is listed, CheapShark answers 404 with an empty list.
        if exc.status != 404:
            raise
        data = {}
    if data == []:
        data = {}
    if not isinstance(data, dict):
        raise unexpected_format("CheapShark")
    results = {}
    for game_id in game_ids:
        entry = data.get(game_id)
        if not isinstance(entry, dict) or not entry.get("deals"):
            results[game_id] = None
            continue
        try:
            results[game_id] = parse_game_lookup(game_id, entry)
        except KeyError, TypeError, ValueError, AttributeError, InvalidOperation:
            logger.warning("Unusable CheapShark lookup for game %s: %r", game_id, entry)
            results[game_id] = None
    return results


def parse_price(value):
    price = Decimal(value)
    if not price.is_finite() or price < 0:
        raise ValueError("bad price")
    return price.quantize(Decimal("0.01"))


def parse_deal(deal):
    return {
        "price": parse_price(deal["price"]),
        "retail_price": parse_price(deal["retailPrice"]),
        "store_id": str(deal["storeID"]),
        "deal_id": str(deal["dealID"]),
    }


def parse_game_lookup(game_id, data):
    """Turn a CheapShark game lookup into plain data. Raises ValueError (or KeyError /
    TypeError) when a field the app relies on is missing or not usable."""
    info = data["info"]
    title = info["title"]
    if not isinstance(title, str) or not title.strip():
        raise ValueError("missing title")
    deals = [parse_deal(deal) for deal in data["deals"]]
    return {
        "id": str(game_id),
        "steam_app_id": str(info.get("steamAppID") or ""),
        "title": title.strip(),
        "thumbnail": safe_image_url(info.get("thumb")),
        "cheapest": min(deals, key=lambda deal: deal["price"]),
        "lowest_ever": parse_lowest_ever(data.get("cheapestPriceEver")),
    }


def parse_lowest_ever(ever):
    """CheapShark's cheapestPriceEver as {"price", "date"}, or None when it's missing or unusable.
    It's only the fallback historical low, so a bad value never fails the lookup."""
    try:
        price = parse_price(ever["price"])
    except KeyError, TypeError, ValueError, InvalidOperation:
        return None
    try:
        date = datetime.fromtimestamp(int(ever["date"]), tz=UTC)
    except KeyError, TypeError, ValueError, OverflowError, OSError:
        date = None
    return {"price": price, "date": date}


# ---------------------------------------------------------------------------
# IsThereAnyDeal (optional: needs ITAD_API_KEY)
# ---------------------------------------------------------------------------

ITAD_BASE = "https://api.isthereanydeal.com"


ITAD_SEARCH_RESULTS = 10
ITAD_COUNTRY = "US"  # CheapShark prices are USD, so ITAD's must be too.
# ITAD is optional and a save may make up to three ITAD calls, so a slow ITAD gives up sooner
# than the 10-second limit for CheapShark: a save never waits more than about 15 seconds on it.
ITAD_TIMEOUT_SECONDS = 5


def itad_get(path, params):
    """GET an ITAD endpoint with the API key. Raises ApiError like request_json."""
    return request_json(
        "IsThereAnyDeal",
        "GET",
        f"{ITAD_BASE}{path}",
        params={**params, "key": itad_key()},
        timeout=ITAD_TIMEOUT_SECONDS,
    )


def itad_key():
    return settings.ITAD_API_KEY


def find_itad_id(steam_app_id, title):
    """Match a game to IsThereAnyDeal and return its ITAD ID, or None when nothing matches.

    Tries the Steam app ID first, then a title search that accepts only an exact,
    case-insensitive title match on a result of type "game" (not a DLC, soundtrack or bundle).
    When several games share the title there's no match, rather than a guess that could show
    another game's lowest price. Raises ApiError when ITAD fails.
    """
    if steam_app_id:
        data = itad_get("/games/lookup/v1", {"appid": steam_app_id})
        if not isinstance(data, dict):
            raise unexpected_format("IsThereAnyDeal")
        if data.get("found"):
            return itad_game_id(data.get("game"))
    data = itad_get("/games/search/v1", {"title": title, "results": ITAD_SEARCH_RESULTS})
    if not isinstance(data, list):
        raise unexpected_format("IsThereAnyDeal")
    wanted = title.strip().casefold()
    exact = [
        game
        for game in data
        if isinstance(game, dict)
        and game.get("type") == "game"
        and str(game.get("title", "")).strip().casefold() == wanted
    ]
    return itad_game_id(exact[0]) if len(exact) == 1 else None


def itad_game_id(game):
    game_id = game.get("id") if isinstance(game, dict) else None
    if not isinstance(game_id, str) or not game_id.strip():
        raise unexpected_format("IsThereAnyDeal")
    return game_id.strip()


def itad_history_low(itad_id):
    """The game's lowest-ever US price on ITAD as {"price", "date"}, or None when ITAD has none.
    Raises ApiError when ITAD fails or its entry for the game can't be used."""
    return parse_itad_low(itad_history_entries([itad_id]).get(itad_id))


def itad_history_lows(itad_ids):
    """Lowest-ever US prices for several ITAD games in one request: {itad_id: low or None},
    each low shaped like itad_history_low's. An entry that can't be used is logged and maps to
    None, so it never hides the other games' lows. Raises ApiError when the request fails."""
    entries = itad_history_entries(itad_ids)
    lows = {}
    for itad_id in itad_ids:
        try:
            lows[itad_id] = parse_itad_low(entries.get(itad_id))
        except ApiError:
            logger.warning("Unusable IsThereAnyDeal low for %s: %r", itad_id, entries.get(itad_id))
            lows[itad_id] = None
    return lows


def itad_history_entries(itad_ids):
    """POST historylow for `itad_ids` and return ITAD's entries keyed by game ID."""
    data = request_json(
        "IsThereAnyDeal",
        "POST",
        f"{ITAD_BASE}/games/historylow/v1",
        params={"key": itad_key(), "country": ITAD_COUNTRY},
        json_body=list(itad_ids),
        timeout=ITAD_TIMEOUT_SECONDS,
    )
    if not isinstance(data, list):
        raise unexpected_format("IsThereAnyDeal")
    return {
        entry["id"]: entry
        for entry in data
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }


def parse_itad_low(entry):
    low = entry.get("low") if entry else None
    if not low:
        return None
    try:
        if low["price"]["currency"] != "USD":
            raise ValueError("not USD")
        price = parse_price(str(low["price"]["amount"]))
        date = datetime.fromisoformat(low["timestamp"]) if low.get("timestamp") else None
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise unexpected_format("IsThereAnyDeal") from exc
    return {"price": price, "date": date}
