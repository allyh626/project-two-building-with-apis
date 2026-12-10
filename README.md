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

### API client script

`scripts/api_client.py` uses the API from the command line, the way an outside program would.
It has two commands:

- `list` calls `GET /api/saved-games/` with query parameters and prints the matching games.
- `update` changes one field (`notes`) of one saved game with `PATCH /api/saved-games/<id>/`,
  printing the game before and after.

**Credentials.** The script signs in with a GameWish account (create one at
`/accounts/signup/` if needed). Set the username and password for the current PowerShell
session, or leave them unset and the script asks for them (the password is never shown):

```powershell
$env:GAMEWISH_USERNAME = "your-username"
$env:GAMEWISH_PASSWORD = "your-password"
```

These are ordinary environment variables, not `.env` settings: don't put your password in
`.env` or any committed file. Clear them when you're done with
`Remove-Item Env:GAMEWISH_USERNAME, Env:GAMEWISH_PASSWORD`. `--username` on the command line
also works.

**Running it.** Start the server in one terminal (`uv run python manage.py runserver`), then from
the project root in another:

```powershell
# List: wishlist games, cheapest first (prints the URL requested and a table)
uv run python scripts/api_client.py list --sort price

# Update: replace 6 with an ID from the list (prints BEFORE, AFTER and what changed)
uv run python scripts/api_client.py update 6 --notes "Wait for the summer sale"

# Check the update: q also searches notes
uv run python scripts/api_client.py list --q "summer sale"
```

`list` takes `--tab`, `--q`, `--sort`, `--priority`, `--on-sale`, `--near-low`, `--status`,
`--min-rating`, `--collection` and `--page` (see `--help`). Put `--raw` before the command to
print the full JSON, and `--base-url` to use a server other than `http://127.0.0.1:8000`.

**How it authenticates.** The API accepts only session login, so the script logs in like a
browser: it loads `/accounts/login/` for Django's `csrftoken` cookie, posts the username,
password and token to the login form, and keeps the resulting `sessionid` cookie in a
`requests.Session` for the API calls. The `PATCH` also sends the CSRF token in the
`X-CSRFToken` header. A bad login, a stopped server or an API error prints one line and exits
with code 1.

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
