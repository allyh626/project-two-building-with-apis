# Plan: GameWish (PC game wishlist and price tracker)

> Source PRD: `prd/game-wishlist.md`

## Architectural decisions

Durable decisions that apply across all phases:

- **Project layout**: one Django project with the settings package `config`, and two apps:
  - `accounts`: sign-up (login/logout use Django's built-in auth views).
  - `games`: models, provider service layer, filtering, page views, DRF API, templates, tests.
- **URLs** (records are addressed by integer pk, no slugs):
  - `/` redirects to My games.
  - `accounts` namespace: `/accounts/signup/`, plus Django's `/accounts/login/` and `/accounts/logout/` (logout is a POST).
  - `games` namespace (pages):
    - `/browse/?q=<title>`: live search. Saving is a POST to `/browse/save/`, which redirects back to the same query.
    - `/my-games/`: tab, search, filters, sort and page all live in the query string (`?tab=wishlist|obtained&...`).
    - `/my-games/refresh/`: POST, refreshes the wishlist.
    - `/my-games/<pk>/`: saved-game detail and edit form (pk is the SavedGame's).
    - `/my-games/<pk>/refresh/`, `/my-games/<pk>/obtain/`: POST actions.
    - `/my-games/<pk>/unobtain/`, `/my-games/<pk>/delete/`: GET shows a confirmation page, POST does the action.
    - `/collections/new/`, `/collections/<pk>/edit/`, `/collections/<pk>/delete/` (the last one has a confirmation page).
  - API under `/api/`:
    - `/api/saved-games/` and `/api/saved-games/<pk>/`, with actions `/obtain/`, `/unobtain/`, `/refresh-price/`.
    - `/api/saved-games/<pk>/price-history/`: read-only history of the saved game's `Game`. Addressed by the SavedGame pk, so another user's record returns 404 like every other endpoint.
    - `/api/collections/` and `/api/collections/<pk>/`.
    - `/api/search/?q=<title>`: live search.
- **Models** (all in `games`):
  - `Game`: shared by all users.
    - Unique CheapShark ID, optional Steam app ID and ITAD ID, title, thumbnail.
    - The latest cheapest price, retail price, store and deal ID, and when they were last updated.
    - Historical low price, its date and its source (ITAD or CheapShark).
  - `PriceSnapshot`: FK to `Game`, records the cheapest deal across stores.
  - `SavedGame`:
    - FK to the user (CASCADE) and FK to `Game` (PROTECT). Unique per user and game.
    - State: wishlist or obtained.
    - Notes (blank string, never null).
    - Priority: integer 3/2/1, default 2 (Medium).
    - Rating: decimal 0.5–5.0 in half-steps.
    - Completion status, date added, date obtained.
    - A check constraint enforces which fields each state may have.
  - `Collection`: FK to the user (CASCADE), a name unique per user, and an M2M link to `SavedGame`.
- **Auth**: Django session auth for both pages and API.
  - Every page requires login. Every API view requires authentication.
  - Every queryset is limited to the requesting user, so another user's record returns 404.
- **Providers**:
  - CheapShark is required: its failure aborts the action.
  - ITAD is optional: its failure gives a warning and the action still succeeds.
  - One shared service layer handles both, built from `scripts/check_apis.py`'s request helper and error type. It sends the User-Agent and uses a 10-second timeout.
  - Errors are classified (timeout, connection, 429 with Retry-After, 5xx, 4xx or "no longer listed", bad JSON, unexpected shape).
  - Pages report errors through Django messages. The API returns 503 with a `detail` message.
- **Shared logic**: price refresh, state transitions (mark obtained / mark wishlist) and saved-game filtering live outside the views. Pages and the API both call them.
- **UI**:
  - Tailwind v4 + daisyUI 5, built locally with pytailwindcss. No CDN, no Node.
  - Top nav, card grids, and messages at the top of the page body. A footer credits CheapShark and links to IsThereAnyDeal.
  - `prototypes/wishlist-ui/` is the visual reference.
- **Tooling**:
  - Settings come from `.env` via python-dotenv. The secret key is required.
  - SQLite, uv.
  - Ruff with rules E, F, I, B, UP, DJ at line length 100.
  - Tests use pytest, pytest-django and `responses`, with JSON payload fixtures. Tests never call the real APIs.

---

## Phase 1: Project skeleton and accounts

**User stories**: 1, 2, 3, 4

### What to build

Set up the Django project, the `accounts` and `games` apps, and `.env`-driven settings. Build the base layout (nav, message area, footer) styled with the local Tailwind/daisyUI build. A visitor can sign up and is logged in right away. Users can log in and log out. Any app page, including an empty My games page, redirects anonymous visitors to the login page. Set up pytest so the suite runs.

### Acceptance criteria

- [ ] Startup fails with a clear error when the secret key is missing from `.env`. `.env.example` lists every setting with blank values.
- [ ] Signing up creates an account and lands the user on My games, already logged in.
- [ ] Login and logout work, and logout is a POST.
- [ ] An anonymous request to `/`, `/my-games/` or `/browse/` redirects to login.
- [ ] The compiled CSS is built locally, and pages load no CDN assets.
- [ ] pytest runs, with tests covering sign-up and the login-required redirect. Ruff passes.

---

## Phase 2: Browse games (live CheapShark search)

**User stories**: 6, 7, 12, 50 (search), 52, 53

### What to build

Move the request helper and user-facing error type into the `games` service layer, and add error classification. The Browse page has a GET search form. It calls CheapShark and shows result cards with thumbnail, title and cheapest price. The search box keeps the query. A search with no results shows a helpful message. A provider failure shows a classified plain-language message, never an error page.

### Acceptance criteria

- [x] Searching a title shows result cards with thumbnail, title and cheapest price.
- [x] A search with no results suggests checking the spelling or shortening the title.
- [x] A timeout, connection error, 429 (with the wait time when Retry-After is given), 5xx, bad JSON or an unexpected response shape each produce their own message.
- [x] Every outgoing request sends the app User-Agent and uses a 10-second timeout.
- [x] Tests fake CheapShark with `responses` and cover a successful search, an empty search and each failure type.

---

## Phase 3: Save to wishlist

**User stories**: 5 (saved games), 8, 9, 10, 11, 14, 31

### What to build

Add the `Game`, `SavedGame` and `PriceSnapshot` models. A one-click Save on a Browse result:

1. Gets or creates the `Game`.
2. Records the first snapshot from the search result, with no extra call.
3. Creates a `SavedGame` with the defaults (wishlist, Medium priority, empty notes).
4. Redirects back to the same results with a confirmation message that links to the saved game.

Results the user has already saved show "On wishlist" or "Obtained" with a link instead of Save. Saving a duplicate shows a message and adds nothing. My games lists the user's wishlist as basic cards. The nav shows the wishlist count.

### Acceptance criteria

- [ ] Saving creates exactly one `Game`, one `PriceSnapshot` and one `SavedGame` with the defaults.
- [ ] Saving the same game twice gives an "already in your list" message, and the unique constraint holds.
- [ ] When two users save the same game, they share one `Game` row.
- [ ] A CheapShark failure while saving saves nothing and shows an error message.
- [ ] My games shows only the current user's saved games, and another user's saved-game URL returns 404.

---

## Phase 4: Wishlist cards, detail page and editing

**User stories**: 13, 15, 16, 21, 22

### What to build

Fill in the wishlist cards: current price with retail struck through, discount percentage, store, priority badge, and a Buy button that goes through CheapShark's redirect. Add the saved-game detail page:

- A breadcrumb back to My games.
- The header and the price stats.
- A "Your details" form for priority and notes.

Removing a game goes through a confirmation page that warns its notes, rating and collection links will be lost. The `Game` and its history are kept.

### Acceptance criteria

- [ ] The card and the detail page show price, retail, discount and store, and Buy links to the CheapShark redirect URL with the deal ID.
- [ ] Editing priority and notes saves and shows a success message.
- [ ] Removal requires the confirmation page. After it, the `SavedGame` is gone and the `Game` and its snapshots remain.
- [ ] Editing or removing another user's saved game returns 404.

---

## Phase 5: ITAD matching and historical low

**User stories**: 24, 25, 26, 32, 51

### What to build

*First:* add an ITAD `/games/lookup/v1?appid=` check to `scripts/check_apis.py` and confirm it works.

When a game is saved, try to match it to ITAD:

1. First by Steam app ID.
2. Then by an exact case-insensitive title match.
3. If neither matches, leave the ITAD ID empty for a later retry.

Store the historical low and its source:

- From ITAD when the game is matched.
- Otherwise from CheapShark's lowest-ever price.

Cards and the detail page show:

- the lowest-ever price and its source, with an IsThereAnyDeal credit link
- an "All-time low" badge (at or below the low)
- a "Near all-time low" badge (within 10% above it)
- "Lowest ever: unavailable" when no low is known

An ITAD failure never blocks saving. It adds a warning instead.

### Acceptance criteria

- [ ] Tests cover the matching order: the app ID match wins, title matching is the fallback, and a fuzzy title is rejected.
- [ ] Without an ITAD match, or when ITAD fails, the CheapShark lowest-ever price is used and its source is recorded.
- [ ] The badge thresholds are correct at the boundaries (equal to the low, and exactly 10% above it).
- [ ] An ITAD failure while saving still saves the game and shows a warning.
- [ ] With no ITAD key configured, the app works and uses the CheapShark fallback.

---

## Phase 6: Refresh prices

**User stories**: 23, 27, 28, 29, 30, 50 (refresh), 52

### What to build

Add a refresh button for each game (on the detail page) and a "Refresh prices" button for the whole wishlist (on My games):

- Uses CheapShark's multi-game lookup in batches of up to 25 IDs.
- Skips games refreshed within the last 15 minutes and says when the user can refresh again.
- Updates the `Game`'s latest-price fields every time, but saves a new snapshot only when the cheapest price has changed.
- Retries ITAD matching for games with no ITAD ID yet, and updates the historical low.
- Ends with a summary message (games refreshed, games changed).

Cards show a green ▼ or red ▲ badge comparing the two most recent snapshots. The detail page shows the price-history table (date, price, store, retail, change), newest first.

### Acceptance criteria

- [ ] An unchanged price adds no snapshot, and a changed price adds exactly one.
- [ ] Refreshing again within 15 minutes skips the game and gives a "try again at …" message.
- [ ] Wishlists with more than 25 games are split into multiple batched requests.
- [ ] A game CheapShark no longer lists gives a "no longer listed" message. A CheapShark outage changes nothing and shows an error.
- [ ] The change badge and the history table are correct with 1, 2 and many snapshots.

---

## Phase 7: Obtained games

**User stories**: 33, 34, 35, 36, 37, 38, 39

### What to build

Add the two state transitions:

- **Mark obtained:** sets the obtained date and "Not started", and clears priority.
- **Move back to wishlist:** goes through a confirmation page. It sets Medium priority and clears rating, status and obtained date.

Notes and collections are kept in both directions. Model validation and a database check constraint enforce which fields each state may have. Rating is validated in half-steps from 0.5 to 5.0. The detail form switches to rating and status for obtained games. My games gets Wishlist and Obtained tabs, and obtained cards show stars, status badge, notes preview and obtained date.

### Acceptance criteria

- [ ] Each transition sets and clears exactly the fields listed in the PRD, and keeps notes and collections.
- [ ] The check constraint rejects an invalid combination written directly to the database (for example, an obtained game with a priority).
- [ ] A rating of 3.5 is accepted. 3.3, 0 and 5.5 are rejected.
- [ ] Moving a game back to the wishlist requires the confirmation page.
- [ ] Each tab lists only games in its state.

---

## Phase 8: Collections

**User stories**: 17, 18, 19, 20

### What to build

Add the `Collection` model. Users can create and rename collections, and delete one after a confirmation page. Names are unique per user, and a duplicate gives a form error. A game can belong to any number of collections, chosen on the detail page. My games shows a row of collection buttons with counts and a "New collection" button. Cards show collection chips. Deleting a collection leaves its games saved.

### Acceptance criteria

- [ ] A duplicate name for the same user is rejected with a form error. Two users can use the same name.
- [ ] A game can belong to zero, one or many collections, in either state.
- [ ] Deleting a collection removes only the collection and its links.
- [ ] Another user's collection returns 404, and the detail form offers only the user's own collections.

---

## Phase 9: Search, filter, sort and paginate saved games

**User stories**: 40, 41, 42, 43, 44, 45, 46, 47, 48, 49

### What to build

Add one shared filtering function for saved games, used by My games now and by the API later.

**Wishlist tab:**
- Search title and notes.
- Filter by collection, priority, "on sale now" and "near all-time low".
- Sort by priority (default; ties broken by newest first), price, discount, title or date added.

**Obtained tab:**
- Search title and notes.
- Filter by collection, completion status and minimum rating.
- Sort by rating (default), title or date obtained.

**Paging and state:**
- 10 per page, with page controls and "Showing X–Y of Z".
- The query string keeps all settings when changing pages or returning from a detail page.
- Add Clear filters and a helpful empty state when nothing matches.
- None of this calls a provider.

### Acceptance criteria

- [ ] Each filter and sort, alone and combined, returns the expected games and order.
- [ ] Pagination gives 10 per page with correct counts. An out-of-range page is handled without an error.
- [ ] Filters survive changing pages and the round trip from My games to a detail page and back.
- [ ] With all providers faked as down, My games still lists, filters and sorts.

---

## Phase 10: DRF API

**User stories**: 54, 55, 56, 57, 58, 59, 60, 61

### What to build

Add a session-authenticated API under `/api/`, limited to the requesting user's data. It reuses the shared service, transition, refresh and filtering logic, so the views stay thin. Page-number pagination with 10 per page.

- **Saved games:**
  - List, with the same search, filter and sort options as the pages.
  - Create from a CheapShark game ID only. The server fetches the title, price and other details itself.
  - Retrieve, update (priority, notes, collections, rating, status) and delete.
- **Saved-game actions:** obtain, unobtain and refresh-price.
- **Saved-game price history:** read-only, at `/api/saved-games/<pk>/price-history/`.
- **Collections:** full create, read, update and delete.
- **Read-only:** live search.

The serializers enforce the state and rating rules. Validation errors name the invalid field. A provider outage returns 503 with a `detail` message.

### Acceptance criteria

- [ ] Anonymous requests are refused. Another user's records return 404.
- [ ] Creating with only a CheapShark ID fills in the details from the server. A duplicate gives a validation error.
- [ ] Updates that break the state rules (for example, a rating on a wishlist game) or the rating steps return 400 naming the field.
- [ ] Obtain, unobtain and refresh-price follow the same rules as the pages, including the 15-minute limit.
- [ ] A CheapShark failure returns 503 with `detail`. An ITAD-only failure still succeeds.
- [ ] Results of list filters and pagination match the My games page.
