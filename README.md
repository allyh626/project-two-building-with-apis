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
