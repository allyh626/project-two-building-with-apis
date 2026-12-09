# GameWish

A Django web app for keeping a PC game wishlist, tracking prices across stores
(CheapShark, with historical lows from IsThereAnyDeal), and recording games you've obtained.

## Setup

Requires [uv](https://docs.astral.sh/uv/). No Node toolchain is needed.

```powershell
uv sync
Copy-Item .env.example .env      # then fill in the values
uv run python -c "import secrets; print(secrets.token_urlsafe(50))"   # paste as SECRET_KEY
uv run python manage.py migrate
uv run python manage.py runserver
```

Set `DEBUG=True` in `.env` for local development so the dev server serves the CSS.
The app refuses to start without `SECRET_KEY`.

## Styles

Tailwind CSS v4 + daisyUI 5 are compiled locally (no CDN). The compiled file
`static/css/app.css` is committed. After changing classes in templates, rebuild it:

```powershell
uv run tailwindcss -i assets/tailwind.css -o static/css/app.css --minify
```

## JSON API

A Django REST Framework API under `/api/` uses the same login session as the pages (log in
at `/accounts/login/` first; write requests need the `X-CSRFToken` header). Open `/api/` in a
browser for the browsable API. Lists are 10 per page (`?page=`).

| Endpoint | Methods | Notes |
|---|---|---|
| `/api/saved-games/` | GET, POST | Same `tab`, `q`, filters and `sort` as My games. POST takes only `{"cheapshark_id": "82"}`. |
| `/api/saved-games/<id>/` | GET, PATCH, PUT, DELETE | Update `priority`, `notes`, `collections`, `rating`, `completion_status`. |
| `/api/saved-games/<id>/obtain/`, `/unobtain/` | POST | Change state (409 if already there). |
| `/api/saved-games/<id>/refresh-price/` | POST | 429 with `Retry-After` within 15 minutes of the last refresh. |
| `/api/saved-games/<id>/price-history/` | GET | Newest first. |
| `/api/collections/`, `/api/collections/<id>/` | GET, POST, PATCH, PUT, DELETE | Names unique per user, ignoring case. |
| `/api/search/?q=<title>` | GET | Live CheapShark search. |

A CheapShark outage returns 503 with a readable `detail`; validation errors are 400, keyed by
the field at fault.

## Checks

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## Docs

- PRD: `prd/game-wishlist.md`
- Implementation plan: `plans/game-wishlist.md`
- UI prototype: `prototypes/wishlist-ui/`
