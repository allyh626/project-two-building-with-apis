# GameWish

A Django web app where signed-in users keep a PC game wishlist, track prices across stores, and record games they've obtained.

## Stack

- Python 3.14, dependencies managed with **uv** (no pip, no Node toolchain).
- Django with server-rendered templates, plus Django REST Framework for a JSON API under `/api/`.
- SQLite. Settings come from `.env` via python-dotenv (`.env.example` is committed with blank values).
- Tailwind CSS v4 + daisyUI 5, built locally with the standalone CLI through pytailwindcss. Never use a CDN.
- pytest + pytest-django, with `responses` to fake provider HTTP calls.
- Ruff for linting and formatting (rules E, F, I, B, UP, DJ; line length 100).

## Architecture decisions

- One Django project (settings package `config`) with two apps: `accounts` (sign-up) and `games` (everything else).
- Providers: CheapShark is required (search, current deals, USD). IsThereAnyDeal is optional (historical lows) and must degrade gracefully when it fails.
- Pages and API both use Django session auth. Everything requires login, and every queryset is scoped to the requesting user, so another user's record returns 404.
- Provider client, price refresh, state transitions and saved-game filtering are shared by pages and API. Views and viewsets stay thin.
- Provider failures become plain-language messages (Django messages on pages, 503 from the API), never error pages.
- Prices refresh only when the user asks. No background jobs, schedulers or management commands for refreshing.
- Tests never call the real provider APIs.

## References

- PRD: `prd/game-wishlist.md`
- Implementation plan: `plans/game-wishlist.md`
- UI prototype (visual reference for templates): `prototypes/wishlist-ui/`
- API research: `docs/research/free-item-apis.md`
