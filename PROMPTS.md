# PROMPTS.md — AI Usage Log

This file is the record of AI use on this codebase. At the end of every
agent session, direct the agent to write the session log with this prompt:

> Append a session log to PROMPTS.md at the repo root, under today's date,
> newest entry at the top. Record every prompt I gave you this session, in
> order, including any corrections. End the entry with a short summary:
> the outcome, any places where I deviated from a recommended answer or
> asked follow-up questions, and anything that went sideways.

Two rules:

- Entries are added only by that prompt, never unprompted.
- New entries go at the top. Never rewrite or delete an old entry — the
  log is part of your work, and an honest log of a session that went
  sideways is worth more than a tidy one.

Each entry has this shape:

    ## YYYY-MM-DD — <one-line summary>

    ### Prompts
    1. ...

    ### Summary
    - **Outcome:** what was built and what was kept
    - **Deviations:** recommendations overridden, follow-up questions asked
    - **Sideways:** failures, wrong turns, and how they were caught

## 2026-12-10 — Added REFLECTION.md (answers to the five project reflection questions) and pushed it

### Prompts
1. please update the prompts.md file with the reflection.md addition and push it to github

### Summary
- **Outcome:**
  - `REFLECTION.md` was added. The user wrote it, answering five questions: why CheapShark + IsThereAnyDeal were chosen over other media APIs (such as IMDb), why the UI was prototyped first (login requirement, Browse as the main page), how the `scripts/api_client.py update` PATCH travels through the URLs, serializer and session auth, how My games search, filters, sorts and pages work (`games/filtering.py`, `games/views.py`), and how outdated requirements led to removing features by hand.
  - The agent logged this entry and committed `REFLECTION.md` with `PROMPTS.md` on `main`, then pushed.
- **Deviations:**
  - None. The agent didn't edit or review the reflection text.
- **Sideways:**
  - **Uncommitted CLAUDE.md edits left out.** The working tree also held CLAUDE.md changes (listing `games/pagination.py`, the `CollectionSerializer.validate_name` check, and dropping the "reuse it in the API" note). No session log covers them, so they weren't included in this commit.

## 2026-12-10 — Explored the JSON API, built and documented a command-line API client script

Session ran 2026-12-09 to 2026-12-10.

### Prompts
1. Show me the API endpoints in my project in table format. Choose a list endpoint and a related detail endpoint for me to open in the browser. Explain any authentication needed and give me the URLs for viewing JSON.
2. can you give me a supported query parameter to add to the list url and walk me through how this would be done
3. okay thank you can you give me the endpoint i was just inspecting for item with id 6
4. Walk me through the api/saved-games/6/?format=json endpoint. Show me the associated model, serializer, and view
5. *(pasted, with no message of its own)* Create a Python script in the scripts/ directory that consumes my projects API. The script should have two behaviors: 1. Call one list endpoint with query parameters and print the results. 2. Call one update endpoint that updates one field through the API. Print the before and after results.
6. cna you give me the prompts to run the script from the project root and ensure both behaviors of the script are performed
7. okay ive verified the correspondence bet3ween the api list and the browser, how does the script authenticate to the django application?
8. can you add the scripts run instructions and credential setup to the project docum3entation and update PROMPTS.md with the session log?

### Summary
- **Outcome:**
  - The agent explained the API: a table of all endpoints, `/api/saved-games/` and `/api/saved-games/<id>/` as the list/detail pair, session login, and `?format=json` URLs.
  - It walked through `?sort=price` on the list (how `filter_saved_games()` reads it, and that invalid values are ignored) and through the detail endpoint's route, viewset, `SavedGame`/`Game` models and nested serializers.
  - It added `scripts/api_client.py`. `list` calls `GET /api/saved-games/` with query parameters and prints a table. `update` sends `PATCH` for `notes` on one saved game and prints it before and after, reading it again to show the change was saved. The script logs in through `/accounts/login/` (CSRF cookie, form post, `sessionid` cookie) and sends `X-CSRFToken` on the PATCH. Credentials come from `GAMEWISH_USERNAME`/`GAMEWISH_PASSWORD` or a prompt.
  - The agent tested the script against a scratch copy of the database with a temporary user, on port 8765: list, update, a 404 for another user's game, a wrong password and a stopped server. The real `db.sqlite3` wasn't touched, and the scratch files were deleted.
  - The user ran both behaviors and confirmed the API list matched the browser.
  - It added an "API client script" section to `README.md` (credentials, run commands, how authentication works). Nothing was committed.
- **Deviations:**
  - The agent chose `notes` as the field to update (valid in both states, so it can't break the state rules) and `sort=price` as the example query parameter. The user didn't ask for other choices.
  - Follow-up questions: the detail URL for ID 6, PowerShell commands to run both behaviors, and how the script authenticates.
- **Sideways:**
  - **Formatting.** `ruff format --check` failed twice on the new script (argparse lines, then the table row after an edit). Fixed with `ruff format` each time.
  - **Price column.** The first test run printed prices as `$   4.99`. The agent fixed it before handing the script over.
  - **Pylance warning.** VS Code reported `Import "requests" could not be resolved` because it uses the parent `CIDM3312\.venv`, not the project's `.venv`. `uv run` is unaffected. The fix is to select the project interpreter in VS Code.
  - **Not the shared request helper.** The script uses `requests` directly, not `request_json` from `games/services.py`. That helper sends separate requests with no shared cookies, so it can't keep a login session, and CLAUDE.md reserves it for provider calls.

## 2026-12-09 — Phase 10: DRF API (saved games, actions, price history, collections, live search; 503 for provider outages)

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase ten`
2. yes those three are good for tdd *(approved 3 TDD behaviors: create from a CheapShark ID only with a field-named duplicate error; state and rating rules on update as 400s naming the field; CheapShark failure as 503 with `detail` and an ITAD-only failure still succeeding with a warning)*
3. yes make it pass *(behavior 1 RED approved)*
4. yes move on to behavior two
5. yes make it pass *(behavior 2 RED approved)*
6. yes move onto the last behavior
7. yes *(behavior 3 RED approved, after the repairs described below)*

### Summary
- **Outcome:**
  - Django REST Framework 3.18 added with uv. The API under `/api/` uses session auth only, `IsAuthenticated` and 10 per page. It lives in `games/api.py` (viewsets), `games/serializers.py`, `games/api_urls.py` and `games/pagination.py`.
    - `/api/saved-games/`: the list runs through `filter_saved_games()`, so its results match My games. Create takes only `cheapshark_id` and goes through `wishlist.save_game`. Retrieve, PATCH/PUT and delete are supported. A dead ID is a 400 (new `services.NotListed`). An ITAD failure adds `warning` to the 201.
    - Actions: `obtain` and `unobtain` (409 when already in that state), `refresh-price` (429 with `Retry-After` within 15 minutes; otherwise the game plus `changed` and `warnings`) and `price-history` (newest first).
    - `/api/collections/` full CRUD, with names unique per user ignoring case. `/api/search/?q=` does a live search and marks each result with the user's saved game.
    - `games.api.exception_handler` turns any `ApiError` into a 503 with the same plain `detail` the pages show.
    - `SavedGameSerializer.validate` reuses `SavedGame.clean()` on a copy, so the state rules are written once.
  - 73 new test cases in `games/tests/test_api.py`; 372 pass. Ruff passes. The README has an API table, CLAUDE.md records the API conventions, and the plan's Phase 10 boxes are ticked.
- **Deviations:**
  - All three proposed TDD behaviors and every RED test were approved as proposed.
  - API-specific choices made without asking (recorded in CLAUDE.md): 409 for obtaining an already-obtained game, 429 with `Retry-After` for a too-soon refresh, and 400 on `cheapshark_id` (not 503) for a game CheapShark no longer lists.
- **Sideways:**
  - **Behavior 3 RED needed two test repairs** before it failed properly, with no change to what it checks. The ITAD case read `body["warning"]` and failed with a `KeyError`, so it now uses `.get()`. The shared `unexpected-shape-not-a-list` failure is a valid multi-game lookup answer, so for that case only create is checked (as `test_refresh.py` already does). The first repair attempt missed its anchor because Ruff had reformatted the decorator.
  - **Code review (high) found three real bugs**, each fixed with a regression test:
    - A refresh skipped after the provider calls could return two warnings, and unpacking exactly one crashed with a 500. The first warning is now `detail` and the rest are `warnings`.
    - DRF returns 404 for `?page=abc` or `?page=99`, unlike My games. A pagination class now clamps the page like `Paginator.get_page`.
    - A PATCH racing obtain/unobtain could write the old state back, because it saved every column. Updates now save only the fields sent, a constraint clash is a 409, and `mark_obtained()` / `mark_wishlist()` save only their own fields.
  - **Circular import.** The pagination class was first put in `games/api.py`. DRF loads the default pagination class while the viewsets are being defined, so 70 tests failed on import. It moved to `games/pagination.py`.
  - **Manual check.** The dev server was driven with two throwaway users, `p10_manual` and `p10_other`, against the real CheapShark and ITAD. Search, create, duplicate, dead ID, missing CSRF, state rules, the 15-minute 429, history, collections, obtain/unobtain, another user's 404s, 405, and the page clamp all checked out. The users and their data were deleted afterwards.

## 2026-12-09 — Phase 9: Search, filter, sort and paginate saved games (shared filter function, 10 per page, filters kept across pages and the detail round trip)

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase nine`
2. yes go ahead with those three *(approved 3 TDD behaviors: wishlist filters alone and combined, including the exact 10% near-low boundary; the default sort orders and their tie-breaks; My games paging 10 at a time with page links that keep the filters)*
3. yes make it pass *(behavior 1 RED approved)*
4. yes move on to test two
5. yes make it pass *(behavior 2 RED approved, after the creation-order repair described below)*
6. yes *(go on to behavior 3)*
7. yes make it pass *(behavior 3 RED approved)*
8. yes go ahead with the rest of phase nine

### Summary
- **Outcome:**
  - New `games/filtering.py` with `filter_saved_games(user, params)`, shared by My games now and the API in Phase 10. It returns the sorted, filtered queryset plus the cleaned values (`tab`, `q`, `collection`, `priority`, `on_sale`, `near_low`, `status`, `min_rating`, `sort`). Values that aren't valid choices are ignored rather than causing errors.
    - Wishlist: search title and notes; filter by collection, priority, on sale now and near all-time low; sort by priority (default, newest first on ties), price, discount, title or date added.
    - Obtained: search; filter by collection, completion status and minimum rating; sort by rating (default, unrated last), title or date obtained.
  - My games has one GET form with the search box, a Filters dropdown (native `<details>`, with a count badge), the sort select and Apply. The collection buttons now filter the list (with "All"), and a ✎ link beside each opens rename/delete. The page has 10 per page, « numbers » links (collapsed with "…" when there are many), "Showing X–Y of Z", Clear filters, and a "No games match these filters." empty state.
  - The session remembers each tab's last query string. The detail page's breadcrumbs, Refresh prices and Remove return to the same search, filters, sort and page.
  - 10 new test functions (13 cases) in `games/tests/test_filtering.py`, including My games working with every provider faked as down and no HTTP calls made; 299 pass. Ruff passes, the CSS was rebuilt, the plan's Phase 9 boxes are ticked, and CLAUDE.md records the filtering and remembered-query rules.
- **Deviations:**
  - All three proposed TDD behaviors and every RED test were approved as proposed.
  - Collection buttons changed from opening the rename page (Phase 8) to filtering; renaming moved to the ✎ link.
  - Refresh prices now redirects to `/my-games/?tab=wishlist` (plus any remembered filters) rather than `/my-games/`.
  - Tab links start each tab fresh; the top nav's My games link also resets. Only the breadcrumbs and redirects restore a remembered list.
- **Sideways:**
  - **Behavior 2 passed before any code.** The obtained games had been created in exactly the expected order, and the model's default ordering (newest added first) reproduced it. The creation order was shuffled and the test then failed properly. The assertions were unchanged.
  - **The near-low boundary.** SQLite stores decimals as floats, so multiplying the low by 1.10 could land a hair off the boundary. Prices are compared in whole cents as `price × 10 ≤ low × 11`. An integer-division version (`× 11 / 10`) was caught and replaced before the test run.
  - **Four existing tests repaired**, with no change to what they check: the context key `saved_games` became `page`; the refresh redirect now has `?tab=wishlist`; the query-count test allows the paginator's COUNT and does a warm-up visit, because only the first visit writes the remembered query to the session; and the "lowest ever unavailable" test checks for badge markup, since the Filters dropdown now contains the words "Near all-time low".
  - **Code review (high) found a 500 error:** `"²".isdigit()` is `True`, so `?collection=²` or `?priority=²` (or a 5,000-digit priority) reached `int()` or the database. A `clean_id()` helper now accepts only short ASCII digit strings, with a parametrized regression test.
  - **Manual check.** The dev server was driven with a throwaway user `p9_manual` and 23 placeholder games (paging, out-of-range page, sorts, filters, search, `?collection=²`, empty state, the detail-page back link). The user and the placeholder games were deleted afterwards. One render-to-console attempt failed on the Windows cp1252 console encoding and was rerun writing to a file.

## 2026-12-09 — Phase 8: Collections (create, rename, delete with confirmation, per-user unique names, detail-form checkboxes, collection row and card chips)

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase eight`
2. yes those are good tdd behaviors *(approved 3 TDD behaviors: a duplicate collection name is a form error for the same user only; the detail form offers and accepts only the user's own collections; deleting a collection needs confirmation and keeps its games)*
3. yes you can make it pass nwo *(behavior 1 RED approved, including names matching without regard to case, and the wording "You already have a collection with that name.")*
4. yes *(go on to behavior 2)*
5. ye smake it pass now *(behavior 2 RED approved, with Django's own "Select a valid choice." error for a foreign collection ID)*
6. yes go on to behaviour 3
7. yes that's right, build the rest of the phase *(behavior 3 test approved, including the added "both games still exist" assertion)*

### Summary
- **Outcome:**
  - New `Collection` model (user, name, M2M to `SavedGame`) with a per-user unique constraint on `Lower(name)`, so names that differ only in case count as duplicates. Migration `0004_collection`. Registered in the admin.
  - `CollectionForm` checks for duplicate names itself, because the form has no user field and Django skips the constraint. Pages at `/collections/new/`, `/collections/<pk>/edit/` and `/collections/<pk>/delete/` (with a confirmation page that says how many games stay saved). Create and rename go back to a same-site `next` page, otherwise My games.
  - The "Your details" form, for both wishlist and obtained games, has a checkbox per collection limited to the owner's collections, and a "＋ New collection" link that returns to the game.
  - My games has a row of collection buttons with counts for the open tab, plus "＋ New collection". Wishlist and obtained cards show collection chips. The move-back confirmation now says collections are kept.
  - 26 new tests in `games/tests/test_collections.py` and the access tests; 286 pass. Ruff passes. The plan's Phase 8 boxes are ticked and CLAUDE.md records the collection rules.
- **Deviations:**
  - All three proposed TDD behaviors and every RED test were approved as proposed.
  - Two choices beyond the PRD, both offered for change before approval and kept: names are unique regardless of case, and the duplicate error wording.
  - Until Phase 9 adds filtering, each collection button on My games opens that collection's rename page (where it can also be deleted) rather than filtering the list.
- **Sideways:**
  - **Behavior 3 was green from the start.** The delete view had been built as scaffolding before its test, so the test passed on its first run. Breaking the view on purpose showed the test catches a regression, but first as a `DoesNotExist` error rather than an assertion. An explicit "both games still exist" assertion was added and shown for approval.
  - **Behavior 2 test repair.** Checking that `value="<pk>"` was absent could have matched the priority radio's `value="3"`, so it was narrowed to the collections checkbox before the RED was shown.
  - **Collection row out of order.** A manual run against the dev server showed "Under $10" before "Co-op with friends": Django ignores `Meta.ordering` in queries with aggregation (the counts). The view now orders explicitly, and the counts test checks the order.
  - **Code review (medium) found a race:** two simultaneous creates or renames to the same name could both pass the form check, and the second would hit the database constraint as a 500 error page. The save now catches the `IntegrityError`, shows the same form error and restores the stored name on a failed rename. A test simulates it by skipping the form check.
  - **Output hidden by grep.** In the manual check, lines containing "·" were dropped because grep treated the output as binary; rerun with `grep -a`. The throwaway user `p8_manual` was deleted afterwards.

## 2026-12-09 — Phase 7: Obtained games (mark obtained / move back, state check constraint, half-star ratings, Wishlist and Obtained tabs)

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase seven`
2. yes, approved *(approved 3 TDD behaviors: the two transitions set and clear exactly the PRD's fields and keep notes; a database check constraint rejects fields that don't belong to the state; ratings 0.5–5.0 in half steps are accepted and 3.3, 0 and 5.5 rejected)*
3. yes, approved *(behavior 1 RED approved: a cleared status is stored as `""`, and each transition saves itself)*
4. yes, go on to behaviour 2
5. yes, approved *(behavior 2 RED approved, including the two readings beyond the PRD's wording: a wishlist game must have a priority, and an obtained game must have a status)*
6. yes, go on to behaviour 3
7. yes that looks right *(behavior 3 RED approved: one shared message, "Rating must be from 0.5 to 5.0 in steps of 0.5.")*
8. yes, finish the rest of phase seven

### Summary
- **Outcome:**
  - `SavedGame` gained `rating` (0.5–5.0 in half steps, checked by `validate_rating`), `completion_status` (Not started / In progress / Completed / Abandoned / Endless, `""` on wishlist games) and `date_obtained`, all in one migration, `0003_saved_game_obtained_state`.
  - `mark_obtained()` and `mark_wishlist()` set and clear exactly the PRD's fields and keep notes. Each returns `False` and changes nothing when the game is already in that state, so a double-submitted form can't wipe a rating.
  - The state rules are enforced three ways: the `saved_game_fields_match_state` check constraint, `SavedGame.clean()` (errors name the field), and the forms.
  - New views:
    - `POST /my-games/<pk>/obtain/` (no confirmation, since nothing is lost)
    - `/my-games/<pk>/unobtain/`: GET shows a confirmation page warning that the rating and status will be cleared; POST moves the game back with Medium priority
  - The detail page switches by state:
    - Wishlist games show Buy and "✓ Mark obtained".
    - Obtained games show the status badge, stars, the obtained date and "↩ Move back to wishlist", and the "Your details" form has a rating select and a status select.
    - The breadcrumb links back to the right tab.
  - My games has Wishlist (n) and Obtained (n) tabs in the query string. Obtained cards show stars, a status badge, a notes preview and the obtained date. Obtained games are listed highest rated first, unrated last (full sorting is Phase 9). Refresh prices appears only on the Wishlist tab. Removing a game returns to its tab.
  - 259 tests pass (was 217 at the start of the phase). Ruff check and format pass, `manage.py check` is clean, and the CSS was rebuilt. The five new or changed pages were rendered and their HTML tag balance checked. Phase 7 boxes are ticked in the plan, and CLAUDE.md's data rules were updated.
- **Deviations:**
  - All three TDD behaviors and their REDs were accepted as proposed, with no changes to the assertions.
  - Collections arrive in Phase 8, so "keeps collections" is only checked for notes so far.
  - The check constraint only requires an obtained game's status to be non-empty. Checking that it is one of the five choices is left to model validation. This was offered as an optional tightening and not taken up.
  - Refreshing one obtained game's price is still allowed by the view, but the button only shows on wishlist games (kept as Phase 6 left it).
- **Sideways:**
  - The first edit to `SavedGame` left the old field block in place, duplicating `user`, `game`, `state` and `notes`. This was caught by reading the file back, before anything ran.
  - Adding the constraint broke three older tests that built "obtained" rows by hand (state flipped, no status or date). Their setup now calls `mark_obtained()`; what they assert is unchanged.
  - The TDD cycles made three migrations (`0003`–`0005`). They were never applied to the dev database, so they were deleted and regenerated as one.
  - The tag-balance render check crashed while printing "★" to the Windows cp1252 console. The pages themselves were fine, and the scratch test was deleted.
  - The high code review gave 1 finding, which was fixed: on a database with rows that broke the new rules (possible before Phase 7, for example through the admin), `migrate` would fail with `CHECK constraint failed`. The migration now fixes such rows before adding the constraint. A migration test reproduces the failure without the fix and passes with it.

## 2026-12-09 — Phase 6: Refresh prices (batched CheapShark lookup, 15-minute limit, snapshot on change), change badges and price-history table

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase six`
2. yes those are good *(approved 3 TDD behaviors: a snapshot only when the cheapest price changes, with the Game's latest-price fields updated either way; a refresh within 15 minutes skips the game without a provider call and says "Try again after <time>"; a wishlist over 25 games is fetched in batches of 25, all before anything is written)*
3. yes, make it pass *(behavior 1 RED approved)*
4. yes, move on to behavior 2
5. yes, make it pass *(behavior 2 RED approved, including the "Try again after" wording)*
6. yes you can do the second one now *(taken to mean the next behavior, batching, since behavior 2 was done)*
7. yes, make it pass *(behavior 3 RED approved)*
8. yes, finish the rest of phase six

### Summary
- **Outcome:**
  - One real CheapShark `/games?ids=82,612` call was made first, to shape the test fixtures. Each game in the response has the same shape as the single lookup. Unknown IDs are left out, and when none are known CheapShark returns 404 `[]`.
  - `services.lookup_games(ids)` covers up to 25 IDs. A game that is missing, has no deals or can't be read maps to None ("no longer listed"), so one bad game doesn't hide the others. `services.itad_history_lows(ids)` fetches ITAD lows for many games in one request; `itad_history_low` now wraps it and keeps its Phase 5 behavior.
  - `wishlist.refresh_prices(games)` is shared by pages and, later, the API. It returns a `RefreshResult` (refreshed, changed, skipped, not listed, retry time, ITAD warning). In order, it:
    1. skips games fetched within 15 minutes, without calling CheapShark
    2. fetches every batch of 25 before writing anything, so a CheapShark failure changes nothing
    3. retries ITAD matching for unmatched games, then gets the ITAD lows in one request
    4. in one transaction, updates each Game's latest-price fields, title and thumbnail, applies the historical-low rules, and adds a snapshot only on a price change (the "snapshot only on change" step is now shared with saving)
  - New POST views: `/my-games/refresh/` (wishlist games only) and `/my-games/<pk>/refresh/`. Their summary messages cover games refreshed and changed, "Try again after 3:07 PM" in Central time, "CheapShark no longer lists …", and ITAD warnings. A CheapShark failure gives the classified error plus "No prices were changed. Your saved games are unaffected."
  - Cards and the detail page's Current stat show a green ▼ / red ▲ change badge comparing the two newest snapshots (My games fetches snapshots in one prefetch query). The detail page has a Price history table (date, price, store, retail, change; newest first; "First recorded" on the oldest row) with a "Refresh this price" button. My games has "↻ Refresh prices".
  - 212 tests pass (was 168). Ruff check and format pass, `makemigrations --check` is clean (no migration needed), CSS rebuilt. A live refresh of Portal and LEGO Batman against the real APIs, run inside a rolled-back transaction, confirmed batching, the ITAD low kept for Portal, CheapShark's low as LEGO Batman's fallback, the 15-minute skip message, the history table and the badges. Phase 6 boxes ticked in the plan.
- **Deviations:**
  - All three TDD behaviors were accepted as proposed, with no changes to their assertions.
  - Refresh is also allowed for one obtained game (the button only shows on wishlist games). Phase 7 can decide whether to keep that.
  - A game saved within the last 15 minutes counts as freshly fetched, so refreshing it straight after saving gives the "try again after" message.
- **Sideways:**
  - Behavior 3's RED was a `ValueError` from `lookup_games`'s deliberate 25-ID guard, not an assertion failure. This was explained when the RED was shown, because the missing piece was the batching itself.
  - Test mistakes caught while running them: a message left in the cookie from an earlier POST (cookie cleared, noted as a mechanical repair); a batch-failure callback that would have failed the wrong request (fixed before showing the RED); ITAD failure tests faking the title search when the app-ID lookup is called first; and a five-word date that broke the history-row parsing.
  - The first live check piped its script into `manage.py shell`, which ran it as an interactive session and printed nothing useful. The second run hit a Windows cp1252 error printing "▼", which also rolled the transaction back. The third run, with `-c` and UTF-8 output, worked. No leftover data.
  - The medium code review gave 4 findings, all fixed with tests:
    - an ITAD history-low entry with a non-string `id` could crash a save or refresh
    - one unusable ITAD low in a batch voided every game's low
    - ITAD matching on a big unmatched wishlist could block a refresh for minutes (now capped by a 10-second matching budget per refresh)
    - a refresh used Game state loaded before the slow provider calls, so it could overwrite an ITAD low saved in the meantime (games are now reloaded in the write transaction, and one written meanwhile counts as skipped)

## 2026-12-08 — Phase 5: ITAD matching, historical low with CheapShark fallback, All-time / Near all-time low badges

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase five`
2. yes those are good behaviors *(approved 3 TDD behaviors: the ITAD matching order (app ID, then exact title, fuzzy rejected); an ITAD failure while saving still saves with CheapShark's low and a warning; the badge thresholds at their boundaries)*
3. yes, make it pass *(behavior 1 RED approved)*
4. yes, move on to behavior 2
5. yes, make it pass *(behavior 2 RED approved, including the warning wording)*
6. yes, move on to behavior 3
7. pass it now *(behavior 3 RED approved: exactly 10% above the low counts as "near")*
8. yes, finish the rest of phase five

### Summary
- **Outcome:**
  - The plan's first step (an ITAD `/games/lookup/v1?appid=` check in `scripts/check_apis.py`) was already done in `aac95c1`. Real ITAD responses (lookup, `historylow/v1`, search) were fetched once with the user's key to shape the test fixtures.
  - `Game` gained `itad_id`, `historical_low`, `historical_low_date`, `historical_low_source` (ITAD or CheapShark) and a `low_badge` property ("all_time" at or below the low, "near" up to and including 10% above it). Migration `0002_game_historical_low`.
  - `games/services.py`: `find_itad_id` (Steam app ID lookup, then exact case-insensitive title; several exact matches are accepted only if exactly one is of type "game"), `itad_history_low` (`POST /games/historylow/v1`, country US, USD only), and CheapShark's `cheapestPriceEver` parsed into `lookup_game`'s `lowest_ever`. ITAD calls use a 5-second timeout.
  - `wishlist.save_game` now returns `SaveResult(saved_game, warning)`. ITAD is tried only when a key is set; a game already matched skips matching. An ITAD failure is logged (without the traceback, which could hold the key in the URL) and becomes a yellow warning; the save still succeeds with CheapShark's low. An earlier ITAD low is only ever replaced by a new ITAD low.
  - Wishlist cards show "Lowest ever $X · IsThereAnyDeal/CheapShark" or "Lowest ever: unavailable", plus the 🔥 All-time low / Near all-time low badge. The detail page has a "Lowest ever" stat with date and source, and the badge in the header. The IsThereAnyDeal link appears wherever its data does.
  - 168 tests pass (was 141). Ruff check and format pass, `makemigrations --check` is clean, CSS rebuilt. A live save of Portal and LEGO Batman, rolled back, confirmed the ITAD match and the CheapShark fallback against the real APIs. Phase 5 boxes ticked in the plan.
- **Deviations:**
  - All three TDD behaviors were accepted as proposed. No user corrections.
  - ITAD requests time out after 5 seconds instead of the PRD's 10, so one save can't wait about 30 seconds on the optional provider. CheapShark keeps 10.
  - Title matching rejects ambiguous exact matches (stricter than the PRD's "exact case-insensitive title match").
- **Sideways:**
  - The user's local `.env` ITAD key leaked into the older save tests, which then tried to call ITAD. `conftest.py` now blanks `ITAD_API_KEY` for every test; ITAD tests set it themselves.
  - The medium code review gave 4 findings. Fixed: slow ITAD could stall a save for about 30 seconds (5-second ITAD timeout); an exact title could match the wrong game (ambiguous matches rejected); an ITAD low could be silently replaced by CheapShark's when the key was removed or ITAD had no low. Skipped: a save within 15 minutes of another user's save doesn't retry ITAD; that path makes no provider calls by design, and Phase 6's refresh retries matching.
  - Games saved before this phase have no historical low and show "Lowest ever: unavailable" until Phase 6's refresh fills it in.

## 2026-12-08 — Phase 4: Wishlist cards with deal details, detail-page editing of priority and notes, removal with a confirmation page

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase four`
2. yes those behaviors are good, continue *(approved 3 TDD behaviors: editing priority and notes saves and shows a success message; removal needs the confirmation page and keeps the Game and its snapshots; the card and detail page show price, retail with discount, store name and a Buy link to CheapShark's redirect with the deal ID)*
3. yes you can make it pass *(behavior 1 RED approved)*
4. yes move on to behavior 2
5. yes make it pass *(behavior 2 RED approved, including the heading, warning and success wordings)*
6. yes move on to behavior 3 *(sent twice)*
7. yes *(behavior 3 RED approved, including passing CheapShark's already-encoded deal ID through unchanged)*

### Summary
- **Outcome:**
  - `games/stores.py` holds a fixed CheapShark store ID→name map (checked against the live `/stores` list with one call), with a "Store #N" fallback, and `buy_url()`. It builds `https://www.cheapshark.com/redirect?dealID=…`, decoding then encoding the deal ID once, so CheapShark's already-encoded IDs are never double-encoded. An empty deal ID gives no link.
  - `Game` gained `store_name`, `buy_url` and `discount_percent` (whole percent, half up, capped at 99 unless the game is free).
  - Wishlist cards show a discount badge, a priority badge (shared include `games/includes/priority_badge.html`), the price with retail struck through, "Cheapest at <store>" and "Buy at <store> ↗". The detail page has the Buy button, Current and Retail stats, and a "Your details" form (priority radios, notes) that POSTs to `/my-games/<pk>/` through `WishlistDetailsForm` in `games/forms.py`.
  - `/my-games/<pk>/delete/`: GET shows a confirmation page warning that notes, rating and collection links will be lost. POST deletes only the `SavedGame` (the `Game` and snapshots stay) and redirects to My games with "Removed <title> from your list."
  - 137 tests pass (was 106). Ruff check and format, `manage.py check` and `makemigrations --check` pass (no migration needed). CSS rebuilt. Phase 4 boxes ticked in the plan.
- **Deviations:**
  - All three TDD behaviors were accepted as proposed. No user corrections.
  - Store names are a static map rather than a `/stores` call on each page, so pages make no provider calls.
- **Sideways:**
  - Behavior 1's first draft included a second test (invalid priority). It was cut to keep one test per TDD cycle and added back as a normal test afterwards.
  - A test first matched the radio button markup with its exact whitespace. A scripted replace to fix it silently didn't apply (its search text didn't match the file). This was caught on re-reading, and the assertion was rewritten with a regex.
  - A live check of a Buy link with curl got a 403 from CheapShark (likely bot protection against non-browser clients). Retrying with a browser User-Agent was blocked by the permission check, so the Buy link is left to the manual browser check.
  - The medium code review gave 6 findings. Fixed: the edit form could give an obtained game a priority (the form is now only shown and accepted for wishlist games); a 99.5%+ discount on a paid game showed "−100%"; "Full price" showed for a price above retail; an empty deal ID still showed a Buy button. Skipped: the state rules in model `clean()` (Phase 7 in the plan), and the warning mentioning rating and collections before they exist (user story 21 asks for that wording).

## 2026-12-07 — Phase 3: Save to wishlist (Game, PriceSnapshot, SavedGame), duplicate and outage handling, basic My games and detail pages

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase three`
2. yes those are good tdd behaviors, continue *(approved 3 TDD behaviors: saving creates one Game, one snapshot and one SavedGame with the defaults; a duplicate save says "already in your list" and adds nothing; a CheapShark failure while saving saves nothing and shows an error. Also accepted the one-lookup design for Save)*
3. yes i can pass now *(behavior 1 RED approved)*
4. yes move on to behavior 2
5. yes no w make it pass *(behavior 2 RED approved, including "no CheapShark call for a duplicate")*
6. yes move on to behavior 3
7. yes make it pass *(behavior 3 RED approved: 12 failure cases)*
8. yes go ahead with the rest of phase 3

### Summary
- **Outcome:**
  - Models `Game` (shared, unique CheapShark ID, latest cheapest deal), `PriceSnapshot` (cheapest deal at one time) and `SavedGame` (CASCADE user, PROTECT game, state, notes `""`, priority 3/2/1 default Medium, unique per user and game), with migration `0001_initial` and admin registrations.
  - `services.lookup_game(id)` calls CheapShark `/games?id=` and returns the title, Steam app ID, thumbnail and the cheapest deal across stores. A 404, a 200 `[]` or an empty `deals` list becomes "CheapShark no longer lists this game."
  - `games/wishlist.py` `save_game(user, cheapshark_id)` is shared logic for the pages and the Phase 10 API. It rejects a non-numeric ID (`InvalidGameId`) and an existing save (`AlreadySaved`) without calling CheapShark. It reuses a `Game` refreshed in the last 15 minutes without a call. Otherwise it looks the game up, then in one transaction updates the `Game`, adds a snapshot (for a known `Game` only when the price changed) and creates the `SavedGame`. A save race's `IntegrityError` becomes `AlreadySaved`.
  - `POST /browse/save/` redirects back to `/browse/?q=…` with a success, info or error message. Success and duplicate messages link to the saved game, with the title escaped by `format_html`. CheapShark failures add "Your saved games are unaffected." and are logged.
  - Browse cards show "♡ Save to wishlist" (a POST form with `game_id` and `q`) or "✓ On wishlist · View" / "✓ Obtained · View". My games lists the user's wishlist as basic cards with an empty state. `/my-games/<pk>/` is a minimal detail page (breadcrumb, title, price) that returns 404 for another user's game. The nav shows the wishlist count through a context processor.
  - 99 tests pass (was 61). `ruff check`, `ruff format --check`, `manage.py check` and `makemigrations --check` pass. CSS was rebuilt. The Phase 3 boxes in `plans/game-wishlist.md` were ticked.
  - Live smoke test against real CheapShark: search "portal" (20 cards), save Portal (1 Game, 1 snapshot, linked message), save again ("already in your list"), Browse badge and detail page OK.
- **Deviations:**
  - The PRD says the first snapshot comes "from the search result… no extra call". But the plan requires a CheapShark failure while saving to save nothing, and the API must accept only a trusted ID. So Save makes one `/games?id=` lookup, and the snapshot comes from it. The agent raised this with the TDD proposal and the user accepted it.
  - The store is stored as CheapShark's `storeID`. Showing store names is left to Phase 4.
  - All three TDD behaviors were accepted as proposed.
- **Sideways:**
  - Behavior 1's first run failed with `DoesNotExist` instead of an assertion. Row-count assertions were added first, plus the detail URL stub the test reverses. An earlier draft followed the redirect, which would have sent a second, mismatched CheapShark search; it was changed to check `Location` and the stored messages.
  - Behavior 2's first draft "cleared" the first message by iterating it outside a request, which doesn't update the message storage. It now loads My games to show and clear it.
  - The medium code review gave 5 findings. Fixed: re-saving a `Game` another user saved within 15 minutes no longer calls CheapShark. Also guarded: a 200 `[]` lookup is treated as "no longer listed". The review assumed CheapShark answers unknown IDs that way, but a live check showed a 404 with `[]`, which was already handled. Skipped: the missing check constraint and `mark_obtained()`/`mark_wishlist()` (both Phase 7 in the plan), and SQLite "database is locked" handling.
  - The first live smoke test was piped into `manage.py shell`, whose interactive console broke the `for` loop. It was rerun with `shell -c`.

## 2026-12-07 — Phase 2: Browse games with live CheapShark search, provider service layer, plain-language error messages

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase two`
2. yes those behaviors are good *(approved 2 TDD behaviors: a search shows a card per result with thumbnail, title and cheapest price; each CheapShark failure shows its own plain-language message instead of an error page)*
3. yes you can now make it pass *(behavior 1 RED approved)*
4. yes move on to behavior 2
5. yes make it pass *(behavior 2 RED approved, including the message wording table)*
6. yes finish the rest of phase two
7. okay do all of the acceptance requirements in the plan get carried out by this implementation?
8. yes if you could add those error pages as well and check off the boxes for phase two acceptance criteria
9. the acceptance criteria for phase one have also been implemented correctly right?
10. yes tick the phase one boxes and format the script too

### Summary
- **Outcome:**
  - `games/services.py` is the provider service layer. `ApiError`, `build_headers` and `request_json` moved there from `scripts/check_apis.py`, which now imports them. `ApiError` carries `status` (for Phase 6's "no longer listed") and `detail` (the provider's reason, for logs and the script, never shown to users).
  - Errors are classified into plain-language messages: timeout, TLS failure, connection error, 429 with the `Retry-After` wait in words ("in 30 seconds", "in 3 minutes", "in a few minutes"), 5xx, other 4xx, bad JSON, and unexpected response shape. App User-Agent is `GameWish/0.1`, plus the contact email when set, with a 10-second timeout.
  - `search_games(title)` calls CheapShark `/games?title=&limit=20` and validates each result (non-empty title, finite non-negative price, https-only thumbnail). Anything else becomes the "unexpected format" message.
  - The Browse page follows the prototype: hero search form that keeps the query (cut to 100 characters), result card grid, and empty states for no query, no results ("Check the spelling or try a shorter title.") and search unavailable (links to My games). Failures add "Your saved games are unaffected." and are logged.
  - A project-level `conftest.py` turns on a `responses` mock for every test, so an unregistered request fails instead of reaching a real API. It also holds the shared `logged_in_client` fixture and a `load_fixture()` helper for JSON payloads in `games/tests/fixtures/`.
  - 59 tests pass (was 17). `ruff check` passes. CSS was rebuilt for the new classes.
  - Manual checks: `check_apis.py` ran live on the moved helpers (CheapShark OK, ITAD OK), and a live `search_games("hollow knight")` returned 7 parsed results.
  - After an acceptance-criteria audit (all five met; story 53 only partly covered), friendly `404.html` (in the site layout) and `500.html` (standalone, no context, local CSS only) were added, with tests that the 500 page hides the exception text. 61 tests pass. The Phase 2 boxes in `plans/game-wishlist.md` were ticked.
  - A Phase 1 re-check found all six criteria met (17 Phase 1 tests pass, no CDN references). The only caveat was `ruff format --check` on `scripts/check_apis.py`. At the user's request the Phase 1 boxes were ticked and the script was formatted, so `ruff check` and `ruff format --check` now both pass. The script still runs live (CheapShark OK, ITAD OK).
- **Deviations:**
  - Both proposed TDD behaviors and the proposed message wording were accepted as written.
  - Follow-up question: whether the implementation meets every acceptance criterion. The agent said yes, and noted two gaps: no custom error pages for story 53, and "every request" relying on `request_json` being the only HTTP caller. The user asked for the error pages.
- **Sideways:**
  - Behavior 1's first run crashed with `IndexError` (no request made) instead of failing an assertion. A `len(calls) == 1` assertion was added before showing RED.
  - Behavior 2's first run raised exceptions in every case. The view got an `ApiError` catch as scaffolding, and the test got `raise_request_exception = False` so a crash shows up as a 500 response and fails the `status_code == 200` assertion.
  - The medium code review found that moving `request_json` had dropped the provider's error reason from the script's output (important). Fixed by adding `ApiError.detail`. The six nits were also fixed: "None" titles, NaN/negative prices, TLS errors blaming the user's internet, a trailing space after cutting the query, and "in 0 seconds". The ITAD 401/403 key hint now lives only in the script; the app's ITAD calls arrive in Phase 5.
  - The test fixture first used made-up CheapShark game IDs. After the live run they were changed to the real ones (Portal 82, Portal 2 36).
  - Until the end of the session, `ruff format --check` reported `scripts/check_apis.py`, which was left unformatted until the user decided (see prompt 10).
  - A new 404 test expected an HTML-escaped apostrophe that is really plain template text (the same slip as in Phase 1), and a file-based "no external assets" test was too weak. Both were replaced with checks on the rendered pages.
  - The PROMPTS.md edit failed because the agent's anchor text had the wrong indentation, but the phase commit (789e957) was sent in parallel and pushed without the log. The log went out in a separate follow-up commit.

## 2026-12-07 — Phase 1: Django skeleton, sign-up/login/logout, login-required pages, local Tailwind + daisyUI build

### Prompts
1. `/implement @prd/game-wishlist.md @plans/game-wishlist.md implement phase one`
2. yes i like those behaviors *(approved 3 TDD behaviors: missing SECRET_KEY fails startup; sign-up logs in and lands on My games; anonymous `/`, `/my-games/`, `/browse/` redirect to login)*
3. yes make it pass *(behavior 1 RED approved)*
4. yes you can do the second one now
5. yes make it pass *(behavior 2 RED approved)*
6. yes you can do the third one now
7. yes make it pass *(behavior 3 RED approved)*
8. you can keep the decorators and finish the rest of the phase *(chose per-view `@login_required` over Django's `LoginRequiredMiddleware`)*

### Summary
- **Outcome:**
  - Added Django 6.1 with uv. Created the `config` project and the `accounts` and `games` apps. Settings load from `.env`, and startup raises `ImproperlyConfigured` naming `SECRET_KEY` and `.env` when the key is blank.
  - Sign-up (`/accounts/signup/`, `CreateView` + `UserCreationForm`) logs the user in and redirects to My games. Django's login/logout views are used, and logout is POST-only.
  - `/` redirects to `/my-games/`. `/my-games/` and `/browse/` are placeholder pages behind `@login_required`.
  - Base layout follows the prototype: navbar with Browse/My games and a user dropdown holding the logout form, messages as daisyUI alerts, and a footer crediting CheapShark and linking to IsThereAnyDeal.
  - Tailwind v4 + daisyUI 5 build from `assets/tailwind.css` (the prototype's local `daisyui.mjs` was copied to `assets/`) into `static/css/app.css`, which is committed. No CDN.
  - pytest config added to `pyproject.toml`. 17 tests pass: the 3 TDD behaviors, plus login, the `next` redirect, wrong password, logout by POST and by GET (405), sign-up errors, no external assets, layout links, compiled CSS and `.env.example` contents. `ruff check` passes.
  - README rewritten with setup, CSS rebuild and check commands.
  - Smoke-tested against `runserver` with curl: anonymous redirects, CSS served, sign-up → My games, logout GET 405 / POST 302, and the missing-key error.
- **Deviations:**
  - All three proposed TDD behaviors were accepted as written.
  - The agent raised per-view decorators vs. `LoginRequiredMiddleware`. The user kept the decorators, so every new page must add `@login_required` and be added to the access test.
- **Sideways:**
  - `.env` had no `SECRET_KEY` (and no `DEBUG`), so the agent appended a generated key and `DEBUG=True` to the local, gitignored `.env`.
  - Behavior 3's first run crashed with `IndexError` (empty redirect chain) instead of failing on an assertion. An explicit "should have redirected" assertion was added before showing RED.
  - The first CSS build left out `alert-success` and the other alert colours, because the template builds the class from the message tag. They were safelisted with `@source inline(...)`.
  - One new test expected an HTML-escaped apostrophe that is really plain template text. It was a mechanical fix.
  - Ruff flagged unused imports in Django's generated stubs. The `accounts` stub `models.py`/`admin.py`/`migrations` were removed. `ruff format --check` still reports `scripts/check_apis.py`, which was left unformatted because applying that formatting is still the user's open decision.

## 2026-12-07 — Grilled the app design (23 decisions) and prototyped the UI: top nav + card grid, Tailwind + daisyUI local build

Session ran 2026-12-04 to 2026-12-07.

### Prompts
1. `/grill-me` This media wishlist application will allow users to search for online media available for sale, as well as any market price changes for items that have been added to their wishlist. The tech stack for this project will require the use of django, djangos  REST framework (DRF), SQLite, uv, and Ruff. The chosen external APIs will be used to allow users to browse items and save them to a wishlist, users can leave comments/notes on items added to their wishlist, or make different wishlist collections, add priority rankings to wishlist items, and a section with obtained items from the wishlist with ratings, notes, and a status on the completion of a form of media. Users will be able to browse their saved items with search, filering, and sorting options as well as pagination to keep long lists simple, these features will operate on locally saved data. Users must sign in to manage their saved data, useful messages are shown when the provider is unavailable or when a request fails.
2. yes pc games to search from the chose API, option a *(Q1: media scope)*
3. yes option a, using django and a DRF API *(Q2: templates + DRF API)*
4. yes option a *(Q3: shared Game + per-user record)*
5. yes option a seems the easiest *(Q4: one record with a state field)*
6. i agree with option a, and i like those two rules yes *(Q5: collections)*
7. a, one text field per saved game *(Q6: notes)*
8. yes option a, high medium low *(Q7: priority)*
9. i like option a, could you also add an "endless" option to that progress set? *(Q8: completion status)*
10. half stars from .5 to 5 and it is not required *(Q9: rating)*
11. i choose option a and accept those two rules *(Q10: price refresh)*
12. option a, cheapest price and store the itad low *(Q11: what a snapshot stores)*
13. yes option a *(Q12: CheapShark → ITAD matching)*
14. yes option a with those rules *(Q13: partial provider failure)*
15. i like option a *(Q14: search/filter/sort/pagination)*
16. yes option a, and search requires login *(Q15: auth)*
17. yes i like a *(Q16: DRF API scope)*
18. i like the setup for a, and yes i accept those constraints *(Q17: app layout + DB constraints)*
19. yes i choose b *(Q18: testing)*
20. yes option a *(Q19: settings, secrets, Ruff)*
21. i like option a *(Q20: save flow)*
22. option a and i agree with those rules *(Q21: delete rules)*
23. go with option a *(Q22: wishlist ↔ obtained transitions)*
24. i like the history table option *(Q23: showing price changes)*
25. `/prototype` can you prototype the game wishlist UI layout?
26. *(interrupted the agent mid-question)* `/prototype` can you prototype the decicions weve made that contribute to the game wishlist UI layout?
27. *(answered a question: CSS approach)* i would like to use tailwind css and daisy ui but instead of using the cdn version i would like it to use alocal build setup
28. javascript can be used if you feel its necessary, i would like a top nav and card grid for browsing games which include a link to the wishlist and its details
29. okay perfect i tested the prototype and it is similar to what i imagined for the app, can you update prompts.md with our decisions this session and label the commit "Grill me and prototype sessions"

### Summary
- **Outcome:**
  - **Design decisions (grill-me, 23 questions):**
    - **Scope:** PC games only, via CheapShark (required) + IsThereAnyDeal (ITAD, optional extra).
    - **Architecture:** Django template pages + a DRF API at `/api/`, both using session auth. Project `config/` with two apps, `accounts/` and `games/`.
    - **Models:**
      - Shared `Game` (unique `cheapshark_id`, `itad_id`, latest current/retail price, historical low + its source) with `PriceSnapshot` history.
      - Per-user `SavedGame` with `state = wishlist | obtained`, `UniqueConstraint(user, game)`.
      - `Collection` many-to-many, name unique per user, may hold obtained games.
    - **SavedGame fields:**
      - One `notes` text field.
      - Priority High/Medium/Low, stored 3/2/1, default Medium, wishlist only.
      - Optional half-star rating 0.5–5.0, obtained only.
      - Completion status Not started / In progress / Completed / Abandoned / Endless.
      - `mark_obtained()` / `mark_wishlist()` clear the old state's fields. A `CheckConstraint` backs them up, and un-obtaining asks for confirmation.
    - **Prices:**
      - Refreshed only by a manual button, at most once per 15 minutes per game.
      - Snapshots are saved only when the price changes, plus one on first save.
      - Each snapshot is the cheapest deal across stores.
      - ITAD match by Steam app ID, then exact title. CheapShark `cheapestPriceEver` is the fallback low.
    - **Errors:** CheapShark failure blocks the action; ITAD failure degrades gracefully with a warning. Pages use Django messages, the API returns 503, and browsing saved data never calls a provider.
    - **Browse:** one shared `filter_saved_games()` for pages and API (search, filters, sorts per tab), 10 per page. The latest price is stored on `Game` so filters need no subquery.
    - **Auth:** built-in auth + sign-up page. Login is required everywhere, search included. Owner-only querysets, with a 404 test for other users' items.
    - **API:** CRUD on saved games and collections, plus `obtain`, `unobtain`, `refresh-price`, `price-history` and live `search`. Clients post only a `cheapshark_id`.
    - **Tooling:** pytest + pytest-django + `responses` with JSON fixtures. `.env` via python-dotenv, with an error if `SECRET_KEY` is missing. Ruff `E, F, I, B, UP, DJ` at line length 100.
    - **UX:**
      - Saving is a one-click POST that returns you to the same results.
      - Orphaned `Game` rows are kept, and `SavedGame.game` uses `PROTECT`.
      - Deletes go through confirmation pages.
      - The detail page shows a price-history table, and lists show ▼/▲ change badges.
  - **UI prototype** (`prototypes/wishlist-ui/`):
    - `variants.html` compares three layouts: A sidebar + table, B top nav + card grid, C list/detail.
    - The user chose **B**. `index.html` now has three linked pages in that style:
      - Browse games: CheapShark search cards with Save / "✓ On wishlist · View".
      - My games: Wishlist/Obtained tabs, collection chips, filters dropdown, cards, pagination.
      - Game detail: price stats, edit form, price-history table.
    - Prototype toggles simulate CheapShark or ITAD being down and the 15-minute refresh limit.
  - **CSS stack:**
    - Tailwind v4 + daisyUI 5 with a local build, no CDN and no Node.
    - `pytailwindcss` was added as a uv dev dependency and runs the Tailwind standalone CLI (v4.3.5).
    - daisyUI 5.8.3 is vendored as `daisyui.mjs` and loaded with `@plugin`.
    - Build command: `uv run tailwindcss -i prototypes/wishlist-ui/src.css -o prototypes/wishlist-ui/wishlist.css`.
  - The decisions were also saved to the agent's memory. A PRD (`/to-prd`) is the planned next step.
- **Deviations:**
  - Q6 notes: declined the recommended extra `review` field and kept a single `notes` field.
  - Q8 completion status: chose the simple set (A) over the recommended gamer set (B), and added "Endless" from B.
  - Q9 rating: chose half stars (0.5–5.0) over the recommended whole 1–5 stars.
  - Q10 price refresh: chose a manual button only over the recommended management command + button. Price history will be sparse.
  - CSS: chose Tailwind + daisyUI with a local build over the recommended Bootstrap 5.
  - JavaScript: after the prototype, allowed JS "if necessary", which softens Q2's "no JS". The agent found none needed so far; a `fetch()` save from Browse is an optional later addition.
  - All other recommendations were accepted, several with their extra rules.
- **Sideways:**
  - **First `/prototype` interrupted.** The agent asked about the CSS stack as plain text, and the user interrupted and reissued the command. The question was then asked through the question tool.
  - **Unverified endpoint.** The ITAD-matching decision (Q12) relies on `/games/lookup/v1?appid=`, which the agent was "fairly confident" exists. It hasn't been tested; add it to `scripts/check_apis.py` before building.
  - **Verification workarounds.** Node isn't installed, so the prototype JS couldn't be syntax-checked directly. Instead it was rendered in headless Edge and screenshotted. The first Edge run returned an empty page until a separate browser profile was used.
  - **Prototype fixes before handoff:**
    - A leftover no-op regex in variant B was removed.
    - The default Browse search ("hollow") only matched already-saved games, so the Save button never showed. It was changed to "portal".
  - **uv warning.** Every `uv` command warns that the parent `CIDM3312\.venv` is active. It's harmless, since uv uses the project's own `.venv`.

## 2026-12-02 — Researched game price APIs, chose CheapShark + ITAD, built and verified an API access check script

Session ran 2026-11-25 to 2026-12-02.

### Prompts
1. `/research` Find free external APIs for a Django application where users search for purchasable items, save them, and add their own notes, priority ratings, and/or price tracking. Explore topics such as recipes, books, movies, television, games, music, and more. Compare promising providers using official documentation, including available data, free limits, signup requirements, etc...
2. exit()
3. yes i was thinking of using cheapshar/istheranydeal as well, what do you mean by not being able to build a big cached copy of its catalog?
4. let's go with cheapshark and isthereanydeal
5. `/grill-me` write a short script that makes a real request to my chosen providers (cheapshark and istheranydeal). this script must verify the APIs can be accessed before building the project. it should accept user input, make a meaningsful request to the APT, use my credentials if available, display the selected results, and handle unsuccessful requests and empty results with useful messages. The script will belong to a future django project using uv.
6. A, set up the uv project now *(Q1: project setup)*
7. i think option a is best *(Q2: HTTP library → `requests`)*
8. A, use .env with python-dotenv *(Q3: credentials)*
9. A, skip ITAD and still run CheapShark. there is an api key for isthereanydeal that i need to set up? *(Q4: missing key)*
10. A, argument with a prompt fallback *(Q5: user input)*
11. yeah i like option b *(Q6: search + price lookup for top match)*
12. *(interrupted the agent mid-question)* continue with what you were doing
13. i think a is the best *(Q7: plain-text output)*
14. A, specific messages with no retries *(Q8: error handling)*
15. a *(Q9: fix country to US)*
16. yes b *(Q10: optional CONTACT_EMAIL in User-Agent)*
17. C, one file with print-free functions *(Q11: code structure)*
18. a *(Q12: verify with five manual runs)*
19. yes write the script please
20. *(answered a question)* Standalone (Recommended) *(keep the project out of the parent CIDM3312 uv workspace)*
21. i added my key to .env, do i still keep .env.example?
22. okay i took the key out of the example you can run check two
23. yes commit it on a branch
24. *(pasted the ITAD API key with no message; redacted here)*
25. *(pasted the ITAD API key again; redacted here)*
26. `/diff`, then: how can i verify an unsuccessful request
27. can you give me the codes to run in powershell first one line at a time so i can run them instead of having to copy from a table
28. okay lastly can you walk me through the code: identidy how the api request get made, retrieved, and displayed back to you in the console.
29. thank you, can you update the PROMPTS.md file?
30. *(interrupted)* can you update the prompts.md file

### Summary
- **Outcome:**
  - `docs/research/free-item-apis.md` compares about 30 free item/price APIs using official sources.
  - CheapShark + IsThereAnyDeal were chosen for PC game search and price tracking.
  - A standalone uv project (`pyproject.toml`, `uv.lock`, with `requests` and `python-dotenv`) was set up, along with `.env.example` and `scripts/check_apis.py`. The script searches both providers, fetches prices for the top match, and reports OK/SKIPPED/FAILED with an exit code.
  - All five planned manual checks passed, including a real ITAD key run. Every error message (403, connection, 429, 500, 404, non-JSON, timeout) was triggered on purpose and confirmed.
  - Committed on branch `api-access-check` (`638a81c`), not pushed. The agent then walked through how the code makes, retrieves and displays requests.
- **Deviations:**
  - All 12 grill-me recommendations were accepted.
  - Follow-up questions: what "no bulk caching" means for CheapShark, how to get an ITAD key, whether to keep `.env.example`, how to verify failed requests, one-line PowerShell commands instead of a table, and a code walkthrough.
- **Sideways:**
  - **Shared venv damaged, then restored.** `uv init` silently joined the parent `C:\Users\ally\CIDM3312` uv workspace. While undoing that, an edit to the parent `pyproject.toml` failed (file not read first), but the commands sent in parallel still ran. `uv sync` then uninstalled 17 packages (Django, DRF, pytest, ruff, …) from the shared `CIDM3312\.venv`.
    - Restored: 5 came back from the lock file. The other 12 (pytest, ruff, django-tailwind-cli, …) had been hand-installed and were never in any `pyproject.toml`, so they were reinstalled at their exact prior versions.
    - The parent `uv.lock` was rewritten. Those 12 packages are still undeclared, so a future parent `uv sync` would remove them again.
  - **Agent claims later corrected:**
    - It said CheapShark "bans" catalog caching. The docs actually warn of rate limiting and a possible permanent block.
    - It said `uv run` loads `.env` automatically. `load_dotenv()` is what loads it.
    - It gave an ITAD registration URL (`isthereanydeal.com/apps`) it had made up.
  - **Docs couldn't be fetched.** ITAD's docs (and several other providers' docs during research) block automated fetching, so the ITAD price parsing was written without the docs. The real-key run (check 2) confirmed it was right.
  - **Blank-title bug.** The first blank-title test failed: PowerShell adds an invisible byte-order mark to piped input, so a "blank" title was sent to CheapShark. Fixed by stripping `\ufeff`.
  - **Failed timeout simulations.** A fake proxy gave a connection error instead of a timeout, and httpbin `/delay/15` returned 400 because its maximum is 10 seconds. A 2-second timeout override against `/delay/5` worked.
  - **API key exposure.** The real ITAD key was put into `.env.example`, which gets committed. The agent caught it before the commit and the user blanked it. The key was later pasted into chat twice, and regenerating it was recommended.