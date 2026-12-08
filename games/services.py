"""Provider service layer: the only code that talks to CheapShark and IsThereAnyDeal.

Pages and (later) the API call these functions. They return plain data or raise ApiError,
whose message is written for the user and can be shown as-is.
"""

import logging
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


def request_json(provider, method, url, headers=None, params=None, json_body=None):
    """Send one request and return the parsed JSON, or raise ApiError with a useful message."""
    if headers is None:
        headers = build_headers(settings.CONTACT_EMAIL)
    try:
        response = requests.request(
            method, url, headers=headers, params=params, json=json_body, timeout=TIMEOUT_SECONDS
        )
    except requests.exceptions.Timeout as exc:
        raise ApiError(
            f"{provider} took too long to respond (over {TIMEOUT_SECONDS} seconds)."
            " Try again in a moment."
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
    no_longer_listed = "CheapShark no longer lists this game."
    try:
        data = request_json("CheapShark", "GET", f"{CHEAPSHARK_BASE}/games", params={"id": game_id})
    except ApiError as exc:
        if exc.status == 404:
            raise ApiError(no_longer_listed, status=exc.status, detail=exc.detail) from exc
        raise
    if data == []:
        # Unknown IDs normally get a 404 with this body; treat a 200 the same way.
        raise ApiError(no_longer_listed, detail="empty response")
    if not isinstance(data, dict):
        raise unexpected_format("CheapShark")
    if data.get("deals") == []:
        raise ApiError(no_longer_listed, detail="no deals")
    try:
        return parse_game_lookup(game_id, data)
    except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation) as exc:
        raise unexpected_format("CheapShark") from exc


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
    }
