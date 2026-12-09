# GameWish

A Django web app where signed-in users keep a PC game wishlist, track prices across stores, and record games they've obtained.

## Stack

- Python 3.14, dependencies managed with **uv** (no pip, no Node toolchain).
- Django with server-rendered templates, plus Django REST Framework for a JSON API under `/api/` (`games/api.py`, `games/serializers.py`, `games/api_urls.py`).
- SQLite. Settings come from `.env` via python-dotenv (`.env.example` is committed with blank values).
- Dates are stored in UTC and displayed in US Central time (`TIME_ZONE = "America/Chicago"`).
- Tailwind CSS v4 + daisyUI 5, built locally with the standalone CLI through pytailwindcss. Never use a CDN.
- pytest + pytest-django, with `responses` to fake provider HTTP calls.
- Ruff for linting and formatting (rules E, F, I, B, UP, DJ; line length 100).

## Architecture decisions

- One Django project (settings package `config`) with two apps: `accounts` (sign-up) and `games` (everything else).
- Providers: CheapShark is required (search, current deals, USD). IsThereAnyDeal is optional (historical lows) and must degrade gracefully when it fails.
- Pages and API both use Django session auth. Everything except sign-up and login requires login, and every queryset is scoped to the requesting user, so another user's record returns 404.
- Provider client, price refresh, state transitions and saved-game filtering are shared by pages and API. Views and viewsets stay thin.
- Provider failures become plain-language messages, never error pages. A CheapShark failure aborts the action (Django message on pages, 503 with `detail` from the API). An ITAD failure never blocks: the action succeeds with a warning.
- Prices refresh only when the user asks. No background jobs, schedulers or management commands for refreshing.
- Tests never call the real provider APIs. `conftest.py` blanks `ITAD_API_KEY` for every test, because the local `.env` holds a real key; ITAD tests set the key themselves.
- All provider calls go through `request_json` and `ApiError` in `games/services.py` (`scripts/check_apis.py` imports them from there). Don't write another HTTP client.
- Request timeouts: 10 seconds for CheapShark, 5 seconds for ITAD. ITAD's is shorter on purpose (a deviation from the PRD's 10), so a save that makes up to three ITAD calls can't stall on the optional provider.
- `SECRET_KEY` is required: startup must fail with a clear error when it is missing from `.env`.
- API conventions: session auth only (CSRF header on writes), `IsAuthenticated` everywhere, 10 per page (a bad or out-of-range `page` clamps like My games, via `games/pagination.py`). Updates save only the fields sent, and state changes only their own fields, so neither undoes the other. Provider failures reach DRF as `services.ApiError` and `games.api.exception_handler` turns them into 503 `{"detail"}`; `services.NotListed` (a dead CheapShark ID) is a 400 on `cheapshark_id` instead. State changes are the `obtain`/`unobtain` actions (409 when already in that state); a refresh within 15 minutes is a 429 with `Retry-After`. New API views need no `@login_required` but belong in `test_api.py`'s anonymous-access test.

## Provider terms

- Call CheapShark only for user searches and for games users have saved. Never bulk-fetch or cache its catalog.
- Every Buy link goes through CheapShark's redirect URL with the deal ID.
- Show IsThereAnyDeal values unchanged, and link to IsThereAnyDeal.com wherever its data appears.

## Data rules

- `SavedGame.game` uses `on_delete=PROTECT`. Games nobody has saved are kept with their price history.
- A database check constraint (`saved_game_fields_match_state`), plus model validation (which `SavedGameSerializer.validate` reuses by calling `clean()` on a copy), controls which fields each state may have: wishlist games always have a priority and nothing else; obtained games have no priority, always a completion status and obtained date, and an optional rating. Change state only through `mark_obtained()` / `mark_wishlist()`; each returns `False` and changes nothing when the game is already in that state.
- Collection names are unique per user, ignoring case (`unique_collection_name_per_user` on `Lower(name)`). `CollectionForm.clean_name` checks it, since the form has no user field. Deleting a collection removes only it and its links. The detail form offers only the owner's collections.
- Ratings are 0.5–5.0 in half steps, checked by `validate_rating` in `games/models.py` (the serializer picks it up from the model field).
- A game can be refreshed at most once every 15 minutes. A new `PriceSnapshot` is saved only when the cheapest price changes (plus one when the game is first saved).
- ITAD matching: Steam app ID lookup first, then a title search that accepts only an exact, case-insensitive title on a result of type `game`, and only when exactly one game has that title. No match leaves `itad_id` blank for a later retry.
- Saved-game search, filters and sorts live in `filter_saved_games()` in `games/filtering.py` (reuse it in the API). Invalid query-string values are ignored, never errors. Near all-time low compares prices in whole cents (`price × 10 ≤ low × 11`), because SQLite stores decimals as floats. Every sort ends in `-pk` so pages are stable.
- My games remembers each tab's last query string in the session (`my_games_url(request, state)`); the detail breadcrumbs and the refresh and remove redirects use it to return to the same filters and page.
- Historical low: use ITAD's low when it gives one, otherwise CheapShark's lowest-ever price, and always store the source. A stored ITAD low is replaced only by a newer ITAD low, and a stored low is never cleared.

## References

- PRD: `prd/game-wishlist.md`
- Implementation plan: `plans/game-wishlist.md`
- UI prototype (visual reference for templates): `prototypes/wishlist-ui/`
- API research: `docs/research/free-item-apis.md`
