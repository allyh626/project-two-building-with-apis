"""Use the GameWish JSON API from the command line, the way an outside client program would.

Two commands:
    list    GET /api/saved-games/ with query parameters, and print one page of the results.
    update  PATCH one field (notes) of one saved game, and print the game before and after.

Usage (start the server first: uv run python manage.py runserver):
    uv run python scripts/api_client.py list --sort price
    uv run python scripts/api_client.py list --tab obtained --min-rating 4.0
    uv run python scripts/api_client.py list --priority 3 --on-sale --raw
    uv run python scripts/api_client.py update 6 --notes "Wait for the summer sale"

Logging in: the API uses the same session login as the site, so the script signs in at
/accounts/login/ like a browser would. It fetches the login page to get Django's CSRF cookie,
posts the username and password with that token, and keeps the session cookie for the API
calls. The update also sends the CSRF token in the X-CSRFToken header, which Django REST
Framework requires on writes with session login. Credentials come from --username or the
GAMEWISH_USERNAME environment variable, and GAMEWISH_PASSWORD, or else a prompt (the password
is never shown).

The update changes `notes` because every saved game has notes, wishlist or obtained, so the
change never breaks the rules about which fields each state may have.

Exit code: 0 on success, 1 on any failure (server not running, bad login, API error).
"""

import argparse
import getpass
import json
import os
import sys

import requests

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
LOGIN_PATH = "/accounts/login/"
SAVED_GAMES_PATH = "/api/saved-games/"
TIMEOUT_SECONDS = 10

PRIORITY_LABELS = {3: "High", 2: "Medium", 1: "Low"}


class ClientError(Exception):
    """A failure, with a message ready to print."""


class GameWishClient:
    """A logged-in session with the GameWish site. It keeps the session and CSRF cookies."""

    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def send(self, method, path, **kwargs):
        url = f"{self.base_url}{path}"
        try:
            return self.session.request(method, url, timeout=TIMEOUT_SECONDS, **kwargs)
        except requests.exceptions.ConnectionError as exc:
            raise ClientError(
                f"Couldn't connect to {self.base_url}. Is the server running? "
                "Start it with: uv run python manage.py runserver"
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise ClientError(f"{url} took over {TIMEOUT_SECONDS} seconds to answer.") from exc
        except requests.exceptions.RequestException as exc:
            raise ClientError(f"The request to {url} failed: {exc}") from exc

    def log_in(self, username, password):
        # Loading the login page makes Django set the csrftoken cookie the form needs.
        self.send("GET", LOGIN_PATH)
        token = self.session.cookies.get("csrftoken")
        if not token:
            raise ClientError(f"{LOGIN_PATH} didn't set a CSRF cookie. Is this a GameWish site?")
        response = self.send(
            "POST",
            LOGIN_PATH,
            data={"username": username, "password": password, "csrfmiddlewaretoken": token},
            allow_redirects=False,
        )
        # A good login redirects to My games; a bad one shows the form again (200).
        if response.status_code != 302:
            raise ClientError("Login failed: check the username and password.")

    def get_json(self, path, params=None):
        return check(self.send("GET", path, params=params))

    def patch_json(self, path, data):
        # Login rotates the CSRF token, so read the cookie now rather than keeping the old one.
        headers = {"X-CSRFToken": self.session.cookies.get("csrftoken", "")}
        return check(self.send("PATCH", path, json=data, headers=headers))


def check(response):
    """The response's JSON, or ClientError naming the status and the API's explanation."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.status_code >= 400:
        raise ClientError(
            f"{response.request.method} {response.url} failed "
            f"({response.status_code} {response.reason}): {describe_error(body)}"
        )
    if body is None:
        raise ClientError(f"{response.url} didn't return JSON. Is the URL right?")
    return body


def describe_error(body):
    """DRF errors are {"detail": "..."} or {"field": ["message", ...]}: make either one line."""
    if isinstance(body, dict):
        if "detail" in body:
            return str(body["detail"])
        return "; ".join(
            f"{field}: {' '.join(map(str, messages)) if isinstance(messages, list) else messages}"
            for field, messages in body.items()
        )
    return "no details given" if body is None else json.dumps(body)


# ---------------------------------------------------------------------------
# list: GET /api/saved-games/ with query parameters
# ---------------------------------------------------------------------------


def list_params(args):
    """The query string, from only the options given. The server ignores invalid values."""
    params = {
        "tab": args.tab,
        "q": args.q,
        "sort": args.sort,
        "priority": args.priority,
        "status": args.status,
        "min_rating": args.min_rating,
        "collection": args.collection,
        "page": args.page,
        "on_sale": "1" if args.on_sale else None,
        "near_low": "1" if args.near_low else None,
    }
    return {key: value for key, value in params.items() if value is not None}


def run_list(client, args):
    params = list_params(args)
    response = client.send("GET", SAVED_GAMES_PATH, params=params)
    print(f"GET {response.url}")
    data = check(response)

    if args.raw:
        print(json.dumps(data, indent=2))
        return

    results = data["results"]
    print(f"{data['count']} saved game(s) match. This page shows {len(results)}.")
    if not results:
        return
    print()
    print(f"{'ID':>4}  {'Title':<40}  {'Price':>8}  {'Low':>8}  Details")
    for saved in results:
        game = saved["game"]
        title = game["title"] if len(game["title"]) <= 40 else game["title"][:37] + "..."
        price = f"${game['current_price']}"
        low = f"${game['historical_low']}" if game["historical_low"] is not None else "-"
        print(f"{saved['id']:>4}  {title:<40}  {price:>8}  {low:>8}  {state_details(saved)}")
    if data["next"]:
        print(f"\nNext page: {data['next']}")


def state_details(saved):
    if saved["state"] == "wishlist":
        return f"wishlist, {PRIORITY_LABELS.get(saved['priority'], saved['priority'])} priority"
    rating = f", rated {saved['rating']}" if saved["rating"] is not None else ", unrated"
    return f"obtained, {saved['completion_status'].replace('_', ' ')}{rating}"


# ---------------------------------------------------------------------------
# update: PATCH one field of /api/saved-games/<id>/
# ---------------------------------------------------------------------------


def run_update(client, args):
    path = f"{SAVED_GAMES_PATH}{args.id}/"

    before = client.get_json(path)
    print_saved_game("BEFORE", f"GET {client.base_url}{path}", before, args.raw)

    # PATCH sends only the field being changed; the API saves only the fields sent.
    client.patch_json(path, {"notes": args.notes})

    # Read it again rather than trusting the PATCH reply, to show the change was saved.
    after = client.get_json(path)
    print()
    print_saved_game("AFTER", f"PATCH then GET {client.base_url}{path}", after, args.raw)

    print()
    if before["notes"] == after["notes"]:
        print("notes was already that value: nothing changed.")
    else:
        print(f"notes changed: {before['notes']!r} -> {after['notes']!r}")


def print_saved_game(heading, request_line, saved, raw):
    print(f"--- {heading} ({request_line}) ---")
    if raw:
        print(json.dumps(saved, indent=2))
        return
    print(f"id:          {saved['id']}")
    print(f"title:       {saved['game']['title']}")
    print(f"state:       {state_details(saved)}")
    print(f"collections: {saved['collections']}")
    print(f"notes:       {saved['notes']!r}")


# ---------------------------------------------------------------------------


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Use the GameWish JSON API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"default: {DEFAULT_BASE_URL}")
    parser.add_argument(
        "--username", default=os.environ.get("GAMEWISH_USERNAME"), help="or GAMEWISH_USERNAME"
    )
    parser.add_argument("--raw", action="store_true", help="print the full JSON")
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list", help="list saved games with query parameters")
    listing.add_argument("--tab", choices=["wishlist", "obtained"])
    listing.add_argument("--q", help="search titles and notes")
    listing.add_argument(
        "--sort",
        help="wishlist: priority, price, discount, title, added; obtained: rating, title, obtained",
    )
    listing.add_argument("--priority", type=int, choices=[1, 2, 3], help="wishlist: 3 is High")
    listing.add_argument("--on-sale", action="store_true", help="wishlist: below retail")
    listing.add_argument("--near-low", action="store_true", help="wishlist: near all-time low")
    listing.add_argument(
        "--status",
        choices=["not_started", "in_progress", "completed", "abandoned", "endless"],
        help="obtained: completion status",
    )
    listing.add_argument("--min-rating", help="obtained: e.g. 4.0")
    listing.add_argument("--collection", type=int, help="a collection ID")
    listing.add_argument("--page", type=int)

    update = commands.add_parser("update", help="change one saved game's notes")
    update.add_argument("id", type=int, help="the saved game's ID (see the list command)")
    update.add_argument("--notes", required=True, help='the new notes ("" clears them)')

    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    username = args.username or input("Username: ")
    password = os.environ.get("GAMEWISH_PASSWORD") or getpass.getpass("Password: ")

    client = GameWishClient(args.base_url)
    try:
        client.log_in(username, password)
        if args.command == "list":
            run_list(client, args)
        else:
            run_update(client, args)
    except ClientError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # Game titles can hold characters a Windows console can't show: don't crash on them.
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
