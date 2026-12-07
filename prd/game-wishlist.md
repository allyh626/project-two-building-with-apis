# PRD: GameWish (PC game wishlist and price tracker)

## Problem Statement

I want to buy PC games when they are cheap, but prices change across about 30 stores (Steam, GOG, Humble, Fanatical and others) and I can't watch them all. I keep a mental list of games I want, and I lose track of:

- which ones are on sale now
- whether a sale is actually good compared with the lowest price the game has ever had
- why I wanted each game

Once I buy a game I have no record of whether I've played it, finished it, or liked it. Lists of more than a handful of games quickly get hard to scan, and when a price site is down I get no clear explanation.

## Solution

GameWish is a Django web app where a signed-in user:

1. **Browses** PC games by title, using live data from CheapShark, and saves any result to a wishlist in one click.
2. **Manages a wishlist:**
   - Each saved game has a priority (High/Medium/Low), free-text notes, and optional membership in any number of the user's own named collections (for example "Co-op with friends" or "Under $10").
3. **Tracks prices:**
   - Each wishlist game shows the current cheapest price and store, the discount from retail, and a ▼/▲ badge for the change since the last recorded price.
   - It also shows the historical low (from IsThereAnyDeal, or CheapShark as a fallback) with an "All-time low" or "Near all-time low" badge.
   - A detail page shows the full price-history table.
   - Prices update when the user clicks Refresh.
4. **Records obtained games:**
   - "Mark obtained" moves a game to the Obtained section.
   - There, it has an optional half-star rating (0.5–5.0), a completion status (Not started / In progress / Completed / Abandoned / Endless), and its notes.
5. **Finds things in long lists:**
   - Saved games can be searched, filtered and sorted, 10 per page.
   - All of this runs on locally saved data, so it works even when the price providers are down.
6. **Gets clear messages:**
   - A provider outage, rate limit or failed request produces a plain-language message instead of an error page.
   - The rest of the app keeps working.

A DRF JSON API exposes the same data and actions for the signed-in user.

## User Stories

### Accounts and access

1. As a visitor, I want to create an account with a username and password, so that I can keep my own wishlist.
2. As a new user, I want to be logged in right after signing up, so that I can start saving games immediately.
3. As a user, I want to log in and log out, so that my saved games are private to me.
4. As a visitor who is not logged in, I want to be sent to the login page when I open any app page (including game search), so that it's clear I need an account.
5. As a user, I want to be unable to see, edit or delete another user's saved games or collections, so that my data stays private. Attempts should behave as "not found".

### Browsing and saving games

6. As a user, I want to search PC games by title, so that I can find a game I'm interested in.
7. As a user, I want each search result to show the game's title, cover/thumbnail and cheapest current price, so that I can judge it at a glance.
8. As a user, I want to save a search result to my wishlist with one click, so that collecting several games is quick.
9. As a user, I want to stay on the same search results after saving, with a confirmation message and a link to the saved game, so that I don't lose my place.
10. As a user, I want results I've already saved to show "On wishlist" or "Obtained" with a link to the saved game instead of a Save button, so that I don't save duplicates.
11. As a user, I want a clear message if I try to save a game that is already in my list, so that I understand why nothing new was added.
12. As a user, I want a helpful message when a search finds nothing, so that I know to check the spelling or shorten the title.
13. As a user, I want a "Buy" link that takes me to the store's deal, so that I can purchase the game. The link goes through CheapShark's redirect.

### Wishlist management

14. As a user, I want newly saved games to default to Medium priority, empty notes and no collections, so that saving needs no extra input.
15. As a user, I want to set a game's priority to High, Medium or Low, so that I can rank what I want most.
16. As a user, I want to write and edit notes on a saved game, so that I remember why I wanted it or what price I'm waiting for.
17. As a user, I want to create, rename and delete my own named collections, so that I can group games my way.
18. As a user, I want collection names to be unique within my account, so that I don't create confusing duplicates.
19. As a user, I want to add a game to several collections, or none, so that one game can belong to many groups.
20. As a user, I want deleting a collection to leave its games saved, so that I don't lose games by tidying up.
21. As a user, I want to remove a game from my list after a confirmation step warning that its notes, rating and collection links will be lost, so that I don't delete by accident.

### Price tracking

22. As a user, I want each wishlist game to show its current cheapest price, the store, and the retail price with the discount percentage, so that I can see how good the deal is.
23. As a user, I want a green ▼ or red ▲ badge showing how much the price changed since the previous recorded price, so that I can spot changes quickly.
24. As a user, I want to see the game's lowest-ever price and where that figure came from (IsThereAnyDeal or CheapShark), so that I can judge whether to buy now.
25. As a user, I want an "All-time low" or "Near all-time low" badge, so that great deals stand out.
26. As a user, I want a "Lowest ever: unavailable" label when no historical low is known, so that a missing value isn't confusing.
27. As a user, I want a Refresh prices button for my wishlist and a refresh button for a single game, so that I can update prices when I choose.
28. As a user, I want a message telling me when I can refresh again if I refresh too soon (within 15 minutes for the same game), so that I understand why nothing happened.
29. As a user, I want a summary after a refresh (how many games were refreshed and how many changed), so that I know it worked.
30. As a user, I want a game's detail page to show a price-history table (date, price, store, retail, change), newest first, so that I can see how the price has moved.
31. As a user, I want every saved game to start with one price record from when I saved it, so that history begins immediately.
32. As a user, I want a link to IsThereAnyDeal shown next to its data, so that the source is credited.

### Obtained games

33. As a user, I want to mark a wishlist game as obtained, so that it moves to my Obtained section.
34. As a user, I want a newly obtained game to start as "Not started" with no rating and no priority, so that I fill those in when I'm ready.
35. As a user, I want to set an optional rating from 0.5 to 5.0 in half-star steps, so that I can record how much I liked it.
36. As a user, I want to set a completion status of Not started, In progress, Completed, Abandoned or Endless, so that I can track my progress, including for games that never end.
37. As a user, I want to keep using notes on obtained games, so that I can record my thoughts about the game.
38. As a user, I want to move an obtained game back to the wishlist after a confirmation that its rating and status will be cleared, so that I can undo a mistake.
39. As a user, I want obtained games to keep their collections and notes when they change state, so that nothing I wrote is lost.

### Finding saved games

40. As a user, I want separate Wishlist and Obtained tabs, so that I can focus on one or the other.
41. As a user, I want to search my saved games by title and notes, so that I can find a game quickly.
42. As a user, I want to filter my wishlist by collection, priority, "on sale now" and "near all-time low", so that I can narrow a long list.
43. As a user, I want to filter my obtained games by collection, completion status and minimum rating, so that I can find, say, everything I rated 4+.
44. As a user, I want to sort my wishlist by priority (default; ties broken by newest first), price, discount, title or date added, so that I can view it the way I need.
45. As a user, I want to sort my obtained games by rating (default), title or date obtained, so that my favourites rise to the top.
46. As a user, I want lists split into pages of 10, with page controls and a "Showing X–Y of Z" count, so that long lists stay manageable.
47. As a user, I want my search, filters and sort kept when I change pages or come back from a game's detail page, so that I don't have to set them again.
48. As a user, I want a "Clear filters" option and a helpful empty state when nothing matches, so that I can recover from over-filtering.
49. As a user, I want browsing my saved games to keep working when the price providers are down, so that my own data is always available.

### Errors and outages

50. As a user, I want a clear message when CheapShark is unavailable during search, save or refresh, so that I know to try again later and that my saved games are unaffected.
51. As a user, I want saving and refreshing to still succeed when only IsThereAnyDeal is unavailable, with a warning that the historical low couldn't be updated, so that an optional source never blocks me.
52. As a user, I want a message that says when to try again if a provider rate-limits the app, so that I know how long to wait.
53. As a user, I never want to see a raw error or stack trace, so that the app feels reliable.

### API

54. As an API client using my logged-in session, I want to list my saved games with the same search, filter, sort and pagination options as the pages, so that the API matches the app.
55. As an API client, I want to create a saved game by sending only a CheapShark game ID, so that the server fills in trusted title and price data.
56. As an API client, I want to read, update (priority, notes, collections, rating, status) and delete my saved games, so that I can manage them without the pages.
57. As an API client, I want obtain, unobtain and refresh-price actions on a saved game, so that state changes follow the same rules as the pages.
58. As an API client, I want to create, read, update and delete my collections, so that I can organise games through the API.
59. As an API client, I want a read-only price history for a game, so that I can show price trends.
60. As an API client, I want a live game search endpoint, so that I can find games to save.
61. As an API client, I want a 503 response with a readable "detail" message when a provider is down, and validation errors that name the invalid field, so that I can handle failures.

## Implementation Decisions

### Scope and providers

- **PC games only.** CheapShark is the required provider: live search, current deals across about 30 stores, prices in USD, no key. IsThereAnyDeal (ITAD) is optional: historical lows, needs an API key.
- **Provider rules:**
  - CheapShark is called only for user searches and for games users have saved. Never build or cache its catalog in bulk.
  - All buy links use CheapShark's redirect URL with the deal ID.
  - ITAD values are shown unchanged with a link to IsThereAnyDeal.com.
- **Outgoing requests:**
  - Every request sends an app User-Agent, adding a contact email when one is configured.
  - A 10-second timeout applies.
  - The existing access-check script's request helper and user-facing error type move into the app's service layer and are reused.

### Architecture

- One Django project (settings package named "config") with two apps:
  - **accounts:** sign-up.
  - **games:** models, provider service layer, filtering, page views, the DRF API, templates and tests.
- Pages are server-rendered Django templates. A DRF API under `/api/` exposes the same data.
- **Authentication and access:**
  - Both pages and API use Django session authentication.
  - Every page requires login, including game search.
  - API views require authentication.
  - Every queryset is limited to the requesting user's records, so another user's record returns 404.
- **Shared logic:**
  - The provider client, price refresh logic, state transitions and the saved-game filtering function are shared by the pages and the API.
  - Views and viewsets stay thin.

### Data model

- **Game:** one row per game, shared by all users.
  - Unique CheapShark game ID, Steam app ID (optional), ITAD ID (optional), title, thumbnail.
  - The latest cheapest price, retail price, store and deal ID, plus when they were last updated. These are stored here so list filters and sorts need no subqueries.
  - Historical low price and date, plus its source (ITAD or CheapShark).
- **PriceSnapshot:** price history for a Game.
  - Price, retail price, store, deal ID, fetch time.
  - Records the cheapest current deal across stores, not per-store prices.
- **SavedGame:** one user's record of one game.
  - User, game, state (wishlist or obtained), notes, priority, rating, completion status, date added, date obtained.
  - Unique per user and game.
  - Its link to Game is protected: a Game that saved games still reference can't be deleted.
- **Collection:** user, name, and a many-to-many link to SavedGame.
  - Name unique per user.
  - May contain games in either state.
- **Field rules:**
  - Notes is a single text field that may be blank. It is stored as an empty string, never null.
  - Priority is stored as an integer choice (High 3, Medium 2, Low 1), default Medium, so it sorts correctly.
  - Rating is a decimal from 0.5 to 5.0 in steps of 0.5, optional. Validated in model validation and in the serializer.
  - Completion status is a choice: Not started, In progress, Completed, Abandoned, Endless.
- **State rules:**
  - Priority is set only in the wishlist state. Rating, completion status and obtained date are set only in the obtained state.
  - Enforced by model validation, the serializer, and a database check constraint.
  - Two model methods change state:
    - **Mark obtained:** sets state, obtained date and "Not started", and clears priority.
    - **Mark wishlist:** sets state, priority Medium, and clears rating, status and obtained date.
  - Notes and collections stay in both directions.
- **Deletion:**
  - Deleting a user deletes their saved games and collections.
  - Deleting a saved game or collection deletes only that record and its links.
  - Games with no remaining saved games are kept, with their price history.

### Price tracking behaviour

- **Saving a game:**
  1. Get or create the Game from the CheapShark result.
  2. Record the first PriceSnapshot from the search result's cheapest price. No extra call.
  3. Try to match the game to ITAD:
     - First by Steam app ID through ITAD's lookup endpoint.
     - If that fails, by ITAD title search, accepting only an exact case-insensitive title match.
     - If neither matches, leave the ITAD ID empty and retry on the next refresh.
  4. Create the SavedGame with defaults.
- **Refreshing:**
  - Triggered only by the user: a "refresh my wishlist" action and a "refresh this game" action. No scheduled job or management command.
  - Uses CheapShark's multi-game lookup, in batches of up to 25 IDs.
  - A game refreshed within the last 15 minutes is skipped, and the user is told when they can refresh again.
  - A new PriceSnapshot is saved only when the cheapest price differs from the latest one. The Game's latest-price fields are updated either way.
- **Historical low:**
  - Fetched from ITAD during refresh when the game has an ITAD ID.
  - Otherwise (or when ITAD fails), CheapShark's "cheapest price ever" is used.
  - The source is always stored and shown.
- **Badges:**
  - "All-time low" when the current price is at or below the historical low.
  - "Near all-time low" when it is within 10% above it.
  - The change badge compares the two most recent snapshots.

### Error handling

- **Failures are classified:**
  - **CheapShark failure:** the action fails, nothing is saved, and the user sees an error message saying their saved games are unaffected.
  - **ITAD failure:** the action succeeds without the ITAD data, with a warning.
- **Specific messages for:**
  - timeout
  - connection failure
  - rate limit (429, with the Retry-After time when the provider gives one)
  - provider server error (5xx)
  - rejected request (4xx; for a game CheapShark no longer lists, a "no longer listed" message)
  - invalid JSON
  - unexpected response shapes (treated as a provider failure, not an unhandled exception)
- **Delivery:**
  - Pages show messages through Django's messages framework.
  - The API returns 503 with a "detail" message for provider outages.
- Exceptions are logged and never shown raw.
- Browsing, searching and filtering saved games never call a provider.

### Pages and interactions

- **Visual style:** Tailwind CSS v4 with daisyUI 5, built locally with the Tailwind standalone CLI run through uv (the pytailwindcss dev dependency) and daisyUI loaded as a local plugin file. No CDN and no Node toolchain.
- **Layout:** a top navigation bar on every page (brand, "Browse games", "My games" with the wishlist count, a user menu with log out), with card grids for lists. Messages appear at the top of the page body. A footer credits CheapShark and links to IsThereAnyDeal.
- **Browse games page:**
  - A search form (GET with the title in the query string).
  - A grid of result cards: thumbnail, title, cheapest price.
  - Each card has a Save button (POST) or, for games already saved, a link to the saved game.
  - The search box keeps the query, and saving redirects back to the same results.
- **My games page:**
  - Wishlist and Obtained tabs, a search box, a filters dropdown, a sort control, and Refresh prices on the Wishlist tab.
  - A row of collection buttons with counts, plus "New collection".
  - A card grid and pagination.
  - **Wishlist cards:** discount and priority badges, price with retail struck through, change badge, store and historical low with source, collection chips, Buy button.
  - **Obtained cards:** stars, status badge, notes preview, collections, obtained date.
  - Search, filter, sort, tab and page all live in the query string.
- **Game detail page:**
  - A breadcrumb back to My games.
  - A header with the title, badges, Buy and Mark obtained (or Move back to wishlist).
  - Current, retail and lowest-ever price stats.
  - A "Your details" form: priority, or rating and status; collections; notes.
  - The price-history table with a refresh button for this game.
- **Forms and confirmations:**
  - Every state-changing action is a POST with CSRF protection.
  - Removing a game and moving an obtained game back to the wishlist each go through a confirmation page.
  - Deleting a collection is confirmed too.
- **JavaScript:** none is needed. Dropdowns use native HTML disclosure elements. Small progressive enhancements (such as saving from Browse without a page reload through the API) are allowed later, provided the page still works without them.

### API

- Endpoints, all limited to the requesting user's data:
  - saved games: list (with the same search, filter, sort and pagination as the pages), create, retrieve, update, delete
  - saved-game actions: obtain, unobtain, refresh-price
  - collections: list, create, retrieve, update, delete
  - a game's price history (read-only)
  - live game search
- Creating a saved game accepts only a CheapShark game ID. The server fetches the title, price and other details itself.
- Page-number pagination with 10 per page.

### Configuration and tooling

- **Settings** come from a `.env` file through python-dotenv:
  - secret key (required; startup fails without it)
  - debug flag
  - ITAD API key
  - contact email
- An example env file is committed with blank values. The real env file and the SQLite database are ignored by git.
- Database: SQLite.
- Dependencies are managed with uv.
- **Ruff** checks and formats the code with rule groups E, F, I, B, UP and DJ, at line length 100.

### Testing

- **Tools:** pytest with pytest-django, and the responses library to fake provider HTTP calls. Tests never call the real APIs. Sample provider payloads are kept as JSON fixtures.
- **Priority behaviours to test:**
  - ownership (another user's record returns 404)
  - the unique saved-game rule and its duplicate-save message
  - state transitions clearing the right fields, and the check constraint
  - rating validation (3.5 is accepted, 3.3 is rejected)
  - filtering, sorting and pagination results
  - snapshot saved only when the price changes
  - the 15-minute refresh limit
  - the ITAD matching order and the CheapShark fallback
  - each provider failure producing the right page message and API 503
  - ITAD failure still saving with a warning

## Out of Scope

- Media other than PC games (books, movies, music and others), and any provider other than CheapShark and IsThereAnyDeal.
- Automatic or scheduled price refreshes: no background job, management command or cron task. Only refreshes the user starts.
- Price alerts or notifications (email, CheapShark's alert endpoint, push).
- Per-store price history and per-store charts. Snapshots record only the cheapest deal.
- Price charts or sparklines. History is shown as a table.
- Prices in currencies other than USD.
- Email verification, password reset by email, social login, and DRF token authentication.
- A separate review field. Notes cover thoughts on obtained games.
- A unique 1st/2nd/3rd ranking order, and drag-and-drop reordering.
- Sharing wishlists or collections with other users, and any public pages.
- A JavaScript single-page frontend.
- Bulk import/export, and cleanup of games nobody has saved.
- Deployment to a hosted environment.

## Further Notes

- **ITAD lookup endpoint:** matching by Steam app ID relies on ITAD's game lookup endpoint, which has not been tested yet. Add a check for it to the existing API access-check script before building the matching code.
- **Sparse price history:** refreshes happen only when a user clicks, so history will be sparse for many games, often only 1–3 rows. The table display and change badges were chosen with that in mind.
- **UI reference:** a throwaway UI prototype in the repo's prototypes folder shows the three pages in the chosen style (Browse games, My games, Game detail), with toggles to simulate provider outages. Use it as the visual reference for the templates. The earlier layout comparison sits next to it.
- **Before building:** the existing access-check script has 11 Ruff findings (style only, no functional bugs), which the user plans to fix. Regenerating the ITAD API key is recommended, because it was exposed in an earlier session.
- **Design history:** the design decisions came from a grill-me session logged in the project's prompt log (2026-12-07 entry), which records where the user chose differently from a recommendation.
