# GameWish

A Django web app where signed-in users keep a PC game wishlist, track prices across stores, and record games they've obtained.

## Stack

- Python 3.14, dependencies managed with **uv** (no pip, no Node toolchain).
- Django with server-rendered templates, plus Django REST Framework for a JSON API under `/api/` (DRF is added in Phase 10; not installed yet).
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

## Provider terms

- Call CheapShark only for user searches and for games users have saved. Never bulk-fetch or cache its catalog.
- Every Buy link goes through CheapShark's redirect URL with the deal ID.
- Show IsThereAnyDeal values unchanged, and link to IsThereAnyDeal.com wherever its data appears.

## Data rules

- `SavedGame.game` uses `on_delete=PROTECT`. Games nobody has saved are kept with their price history.
- (Phase 7) A database check constraint, plus model and serializer validation, controls which fields each state may have: priority only on wishlist games; rating, completion status and obtained date only on obtained games. Change state only through `mark_obtained()` / `mark_wishlist()` (both added in Phase 7).
- A game can be refreshed at most once every 15 minutes. A new `PriceSnapshot` is saved only when the cheapest price changes (plus one when the game is first saved).
- ITAD matching: Steam app ID lookup first, then a title search that accepts only an exact, case-insensitive title on a result of type `game`, and only when exactly one game has that title. No match leaves `itad_id` blank for a later retry.
- Historical low: use ITAD's low when it gives one, otherwise CheapShark's lowest-ever price, and always store the source. A stored ITAD low is replaced only by a newer ITAD low, and a stored low is never cleared.

## References

- PRD: `prd/game-wishlist.md`
- Implementation plan: `plans/game-wishlist.md`
- UI prototype (visual reference for templates): `prototypes/wishlist-ui/`
- API research: `docs/research/free-item-apis.md`
