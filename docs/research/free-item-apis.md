# Free item APIs for a "search, save, annotate, track price" Django app

Researched 2026-11-25 against official provider docs, pricing pages, and terms. Free tiers change often, so check again before building.

**How the claims were checked.** Each claim cites the official page it came from. Some official pages returned HTTP 403 to automated fetching: Discogs, Scryfall, BoardGameGeek, the eBay call-limits page, and Kroger. For those, the facts come from search-engine excerpts of the official page and are marked **(via search index)**. Anything I could not confirm on an official source is marked **unverified**.

---

## 1. Summary and recommendation

**Top picks for this project:**

1. **CheapShark** (PC games). Gives **real, current prices** across about 30 stores, plus a "cheapest price ever" figure. It needs no key and no signup. Its one hard rule is that "buy" links must use CheapShark's redirect URL. This is the easiest true price-tracking source. [apidocs.cheapshark.com](https://apidocs.cheapshark.com/)
2. **iTunes Search API** (music albums, movies, ebooks, audiobooks, apps). Gives **real store prices** (`collectionPrice`, `trackPrice`), store links, and artwork. It needs no key. The limit is about 20 calls per minute. It covers several categories through one API. [performance-partners.apple.com/search-api](https://performance-partners.apple.com/search-api)
3. **Google Books API** (books). Gives stable volume IDs and covers. `saleInfo` includes `listPrice`, `retailPrice`, and `buyLink`, but only for ebooks that Google sells in the requesting country. Print-book prices are not included. Price tracking is therefore **partial**. It needs a free API key. [Using the API](https://developers.google.com/books/docs/v1/using), [volumes reference](https://developers.google.com/books/docs/v1/reference/volumes)
4. **TMDB** (movies and TV). The best metadata and images, with a free key. It has **no prices**, so use it for notes and priorities only. Its watch-provider data shows *where* a title can be bought or rented, but not the price. [ToU](https://www.themoviedb.org/api-terms-of-use), [watch providers](https://developer.themoviedb.org/reference/movie-watch-providers)
5. **Optional extra category: Kroger Public Products API** (grocery and kitchen items for a "recipes" theme). It is free with app registration, allows 10,000 calls a day, and returns **regular and promo prices**. Prices require a `locationId`, meaning a specific store. **(via search index)** [Products API overview](https://developer.kroger.com/documentation/api-products/public/products/overview)

**Which APIs support real price tracking:**

| Real price data (can track over time) | Metadata only (notes, priority, rating) |
|---|---|
| CheapShark, IsThereAnyDeal (also has historical lows), iTunes Search, Google Books (ebooks only), Kroger (location-specific), Scryfall (Magic cards, updated daily), Best Buy (signup friction, no caching), UPCitemdb (very low free quota), DummyJSON / Fake Store (fake prices) | TMDB, OMDb, TVmaze, Trakt, RAWG, IGDB, Open Library, MusicBrainz, Last.fm, Deezer, TheMealDB, BoardGameGeek, Comic Vine, Open Food Facts (product data; its separate Open Prices project is crowdsourced and patchy) |

A good design for the "price tracking" feature is a `PriceSnapshot(item, price, currency, fetched_at)` table, filled by a management command or a refresh button. CheapShark and iTunes fit this pattern best. Keep the number of calls low: CheapShark explicitly bans bulk catalog building (see its section).

---

## 2. Comparison table

| Provider | Category | Price data | Auth | Free limits | Signup friction | Notable terms |
|---|---|---|---|---|---|---|
| CheapShark | PC games | **Yes** (USD, about hourly) | None (User-Agent required) | Undisclosed; 429 with Retry-After | None | Must use CheapShark redirect links; no bulk caching |
| IsThereAnyDeal | PC games | **Yes** + history low | API key (app registration) | 1,000 requests / 5 min | Low (verified email) | Must not alter data or strip affiliate tags; no competing app |
| Steam storefront | PC games | Yes (`price_overview`) | None | Unverified | None | **Undocumented / unofficial**; avoid |
| RAWG | Games | No | API key | 20,000 / month | Low | Free plan non-commercial; backlink required |
| IGDB (Twitch) | Games | No | OAuth2 client credentials | 4 req/s | Medium (Twitch account + 2FA) | Free for non-commercial use |
| iTunes Search | Music, movies, ebooks, apps | **Yes** | None | ~20 calls/min | None | Promo art must sit near a store badge; previews may not be cached |
| Google Books | Books | **Partial** (ebooks) | API key | Unverified (shown in Cloud Console) | Low (Google Cloud project) | Can't charge users without permission |
| Open Library | Books | No | None (User-Agent suggested) | 1 req/s; 3 req/s if identified | None | No bulk downloading; use data dumps instead |
| TMDB | Movies, TV | No (buy/rent provider names only) | API key / bearer token | ~40 req/s | Low | Non-commercial; cache at most 6 months; logo and notice required |
| OMDb | Movies, TV | No | API key | 1,000 / day | Low (email) | — |
| TVmaze | TV | No | None | ≥20 calls / 10 s per IP | None | CC BY-SA; link back |
| Trakt | Movies, TV | No | `trakt-api-key` header (+ OAuth for writes) | 500 GET / 5 min | Medium (verified GitHub account) | No catalog mirroring; idle apps deleted after 30 days |
| Discogs | Music (physical) | Marketplace lowest price (Restricted Data) | Token or key/secret | 60/min authed, 25/min unauthed | Low | Data older than 6 h may not be displayed; Restricted Data is non-commercial |
| MusicBrainz | Music | No | None for reads | ~1 req/s per IP | None | Descriptive User-Agent required |
| Last.fm | Music | No | API key | Unpublished | Low | Non-commercial; 100 MB storage cap |
| Spotify | Music | No | OAuth | Dev mode: 5 users; owner needs Premium | **High** | Don't store content indefinitely |
| Deezer | Music | No | None for public reads (unverified) | Quota exists; numbers unverified | Low | — |
| TheMealDB | Recipes | No | Test key `1` | Unstated | None | Test key is for development and education |
| Spoonacular | Recipes | Yes (estimated ingredient cost) | API key | 50 points/day, 1 req/s | Low (no card) | **Cache at most 1 hour**; backlink |
| Edamam | Recipes | — | — | **No free tier** ($9/mo minimum) | — | — |
| Kroger | Grocery | **Yes** (store-specific) | OAuth2 client credentials | 10,000 product calls/day | Low | Terms not reviewed (unverified) |
| Open Food Facts | Food barcodes | No (Open Prices separate) | None (User-Agent required) | 15 reads/min, 10 searches/min | None | ODbL; images CC BY-SA |
| BoardGameGeek | Board games | No | **Bearer token from an approved app** | Unverified | Medium–High (approval) | Non-commercial; XML only |
| Comic Vine | Comics | No | API key | 200 req/resource/hour | Low | Non-commercial; link back |
| Scryfall | Magic cards | **Yes** (daily) | None | 2/s on search; 10/s elsewhere | None | Prices refresh once a day |
| UPCitemdb | Barcodes | **Yes** (offers, lowest/highest) | None on trial | **100/day, 6/min** | None | Paid plans for more |
| Best Buy | Electronics | **Yes** | API key | Unpublished | Medium | **No caching except temporarily** |
| eBay Browse | General | Yes | OAuth app token | 5,000/day (via search index) | **High** (EPN approval) | Limited Release |
| Etsy | Handmade | Yes (unverified) | Key + OAuth | Unverified | **High** (manual review) | — |
| DummyJSON | Fake products | Fake | None | Unstated | None | Writes are simulated, not saved |
| Fake Store API | Fake products | Fake | None | Unstated | None | Only 20 products; no search documented |

---

## 3. Per-provider details

### Games

**CheapShark** — [apidocs.cheapshark.com](https://apidocs.cheapshark.com/) (Postman documenter; the content was read from its published collection)
- **Data:** search with `GET /api/1.0/games?title=batman`, which returns `gameID`, `steamAppID`, `cheapest`, `cheapestDealID`, and `thumb`. Game lookup `GET /games?id=612` returns `cheapestPriceEver {price, date}` plus every store's deal with its price. Multi-lookup handles up to 25 IDs. Store list: `/stores`. Price alerts by email: `/alerts?action=set&email=…&gameID=…&price=…`.
- **Prices:** "Pricing information is updated from stores about once per hour". "Pricing data is always in USD". Deal entries "still exist even when the game is at full price".
- **Auth:** "no authorization or API Key is needed". A User-Agent header is required, ideally `MyApp/1.0 (contact@example.com)`.
- **Terms:** "completely free, the only condition being that you use CheapShark links when sending users to deals" (`https://www.cheapshark.com/redirect?dealID={id}`). You may not use your own affiliate links for any store CheapShark tracks. Attribution is appreciated but not required.
- **Limits and gotchas:** the limit is not published. Going over it returns 429 with Retry-After. "Excessive automated requests to build a cached catalog of data will run into rate limiting issues (including a permanent block)". Save only the items users pick, and refresh their prices sparingly. The `gameID` is stable enough to save.

**IsThereAnyDeal** — [docs.isthereanydeal.com](https://docs.isthereanydeal.com/)
- **Data:** `GET /games/search/v1?title=` returns IDs as UUIDs. `POST /games/prices/v3` takes up to 200 IDs. Also `/games/historylow/v1` and `/games/storelow/v2`. This is the best free source of price *history*.
- **Auth:** "Most of the endpoints will be restricted by either API key or OAuth… you have to register your app". "For some endpoints you might need explicit approval".
- **Limits:** "if your account has verified email, you can make 1000 requests in a 5 minute window." The docs also say "We are about to lower the limits for accounts without verified email", so **verify your email**.
- **Terms:** commercial use is allowed if the app is public, and "Private personal use is allowed". "You SHOULD provide a link to IsThereAnyDeal.com". "You MUST NOT change provided data… can't remove affiliate tags… change prices". You must not build a competitor.

**Steam storefront (`store.steampowered.com/api/appdetails`)**
- There is no official documentation. The official Steam Web API terms cap use at 100,000 calls a day and require a key [steamcommunity.com/dev/apiterms](https://steamcommunity.com/dev/apiterms). That Web API does not cover store prices for third parties: `GetAppPriceInfo` requires a publisher key ([ISteamUser docs, via search index](https://partner.steamgames.com/doc/webapi/ISteamUser)). **Not recommended.** Use CheapShark or ITAD, which already include Steam prices.

**RAWG** — [rawg.io/apidocs](https://rawg.io/apidocs)
- The free plan allows "up to 20,000 requests per month", "For personal and hobby projects", with "Required backlinks to RAWG". The pricing page says the free plan is "Non-commercial projects only". The ToS allows free commercial use below 100k MAU, which conflicts with the pricing page. A student project fits either way. There is no price data. It has good images and stable IDs.

**IGDB** — [api-docs.igdb.com](https://api-docs.igdb.com/)
- It needs a Twitch account with 2FA, a registered app ("Confidential"), and a token from the client-credentials flow. Tokens expire, so refresh them in Django. "rate limit of 4 requests per second", with up to 8 open requests. "free for non-commercial usage". No price fields were seen. Queries use the Apicalypse body syntax, sent as POST.

### Books

**Google Books** — [Using the API](https://developers.google.com/books/docs/v1/using), [Volumes reference](https://developers.google.com/books/docs/v1/reference/volumes), [Terms](https://developers.google.com/books/terms)
- **Search:** `GET /books/v1/volumes?q=…`, with `maxResults` up to 40. Volume IDs such as `_LettPDhwR0C` are stable strings.
- **Auth:** public-data requests "must be accompanied by an identifier" (API key). User bookshelves need OAuth, which this app does not need.
- **Price:** `saleInfo.listPrice` and `retailPrice` (`amount`, `currencyCode`) and `buyLink`. `saleability` is one of FOR_SALE, FREE, NOT_FOR_SALE, or FOR_PREORDER. The data "can depend on the country where the request originates from". No request parameter for country is documented. In practice, many print books return NOT_FOR_SALE with no price.
- **Terms:** "You may not charge users any fee for the use of your application" without Google's permission. The quota (often said to be 1,000 a day) is **unverified**; it appears only in the Google Cloud Console.

**Open Library** — [openlibrary.org/developers/api](https://openlibrary.org/developers/api), [licensing](https://openlibrary.org/developers/licensing)
- It needs no key. Rate limits are "1 request per second" by default and "3 requests per second" with an identifying User-Agent that includes an email. It offers search (`search.json`), works and editions, and covers by ISBN or OLID. "Please do not use our APIs to bulk download metadata". The Internet Archive "does not assert any new copyright" over the data. There is no price data. A good keyless fallback to Google Books.

### Movies and TV

**TMDB** — [Getting started](https://developer.themoviedb.org/docs/getting-started), [Rate limiting](https://developer.themoviedb.org/docs/rate-limiting), [API ToU](https://www.themoviedb.org/api-terms-of-use)
- **Key:** get it from account settings. You must agree to the ToU, and you should use a desktop browser. The rate limit is "somewhere in the 40 requests per second range", so respect 429 responses.
- **Terms (last updated Oct 20, 2023):** "does not permit any commercial use". Do not "Cache, for longer than 6 months". Use the TMDB logo (less prominent than yours) and the notice "uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB." Delete the data if your license ends.
- **Watch providers:** `flatrate`, `rent`, and `buy` per country, but **no prices**. "you must attribute the source of the data as JustWatch". [Movie watch providers](https://developer.themoviedb.org/reference/movie-watch-providers)

**OMDb** — [omdbapi.com/apikey.aspx](https://www.omdbapi.com/apikey.aspx)
- "FREE! (1,000 daily limit)" with an emailed key. The only paid option is Patreon. Key emails can be delayed for Yahoo and Microsoft addresses. There is no price data. IMDb IDs are stable.

**TVmaze** — [tvmaze.com/api](https://www.tvmaze.com/api)
- It needs no key. It allows "at least 20 calls every 10 seconds per IP address". The license is CC BY-SA, and "linking back to TVmaze" satisfies attribution. "Images can safely be cached indefinitely". Endpoints include `/search/shows?q=` and lookup by IMDb or TVDB ID. TV only, with no prices.

**Trakt** — [Rate limits (via search index)](https://developer.trakt.tv/docs/rate-limiting), [API Use Policy](https://developer.trakt.tv/docs/api-use-policy)
- Send the client ID in the `trakt-api-key` header. Writes need OAuth. Unauthenticated GETs are limited to 500 per 5 min per client ID and IP. App creation requires "a verified GitHub account". Caching is allowed, but not to build "a reusable copy of Trakt's catalog". "Apps with no usage for 30 consecutive days are deleted". There are no prices. It adds little beyond TMDB, which it uses for images anyway.

### Music

**iTunes Search API** — [performance-partners.apple.com/search-api](https://performance-partners.apple.com/search-api)
- It needs no key: `https://itunes.apple.com/search?term=…&entity=album` (also `movie`, `ebook`, `software`, `audiobook`, `podcast`, and more). Lookup is by ID. It returns `collectionPrice`, `trackPrice`, `trackViewUrl` / `collectionViewUrl`, and `artworkUrl100`.
- "limited to approximately 20 calls per minute (subject to change)". "Large websites should set up caching logic". Promotional content (art, previews) may be used only "to promote store content" near a "Download on iTunes/App Store" badge. Previews may not be downloaded or cached. Store country handling (a `country` parameter that defaults to US) is **unverified**: I did not confirm it on the page.

**Discogs** — [developers (via search index)](https://www.discogs.com/developers), [Search endpoint (via search index)](https://www.discogs.com/developers/resources/database/search-endpoint.html), [API Terms of Use (via search index)](https://support.discogs.com/hc/en-us/articles/360009334593-API-Terms-of-Use)
- Database search requires authentication; a personal access token is enough. Limits are 60/min authenticated and 25/min unauthenticated, per IP. Marketplace stats include `lowest_price` and `num_for_sale`, which is real price data for vinyl and CDs.
- **But** the terms classify marketplace pricing as "Restricted Data" (no commercial use), forbid displaying content "more than six (6) hours older" than Discogs, and forbid caching "longer than is necessary". Storing price history conflicts with that. Treat Discogs as metadata-only and link out for prices.
- During this research, an unauthenticated request to `api.discogs.com` returned an `x-discogs-ratelimit: 25` header, which matches the documented unauthenticated limit.

**MusicBrainz** — [API](https://musicbrainz.org/doc/MusicBrainz_API), [Rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting)
- Reads need no auth. Responses are XML by default; add `fmt=json`. The limit is about 1 req/s per IP, and going over it means "all your requests will be declined (http 503)". A User-Agent such as `App/1.0 ( contact )` is required. "Non-commercial use of this web service is free". The data license page was not reviewed, so the CC0 status is **unverified**. There are no prices.

**Last.fm** — [API](https://www.last.fm/api), [API ToS](https://www.last.fm/api/tos)
- Free API account with a key. "solely for non-commercial purposes". The 100 MB "Reasonable Usage Cap". You must credit Last.fm and link back. Numeric rate limits are not published. There are no prices.

**Spotify Web API** — [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes), [Feb 2026 migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide), [Developer Terms](https://developer.spotify.com/terms)
- **Recently restricted.** Since Feb 11, 2026, development mode requires the app owner to have **Spotify Premium**, allows 5 users per app, caps search `limit` at 10, and has removed batch and browse endpoints. Since May 15, 2025, extended quota is open only to organizations with ≥250k MAU. The terms say "Do not store Spotify Content indefinitely". **Not recommended.**

**Deezer** — [developers.deezer.com/api](https://developers.deezer.com/api), [Developer FAQ (via search index)](https://support.deezer.com/hc/en-gb/articles/360011538897-Deezer-FAQs-For-Developers)
- There is "a query quota", but its numbers are **unverified**. Whether public search needs no key is also **unverified** from the docs. There are no prices. It adds nothing over iTunes for this app.

### Recipes and kitchen

**TheMealDB** — [themealdb.com/api.php](https://www.themealdb.com/api.php)
- Test key `1` is allowed "during development of your app or for educational use". Endpoints: `search.php?s=`, `lookup.php?i=`, and filters by ingredient, category, and area. Multi-ingredient filters and the full listing need a supporter key. "you must become a supporter if releasing publicly on an appstore." No prices and no rate limit are stated. A good fit for "save recipes + notes + priority".

**Spoonacular** — [Pricing / FAQ](https://spoonacular.com/food-api/pricing)
- The free plan gives 50 points a day, then "no more calls", at 1 req/s. No credit card is needed if you sign up directly (not through RapidAPI). A backlink is required. There is a price feature: "Estimated prices are based on average aggregated supermarket data". **But** cached data may be kept for at most 1 hour, which rules out saving recipe data or prices locally. A student/hackathon plan costs $10/mo via RapidAPI.

**Edamam** — [Recipe Search API](https://developer.edamam.com/edamam-recipe-api)
- **No free tier.** The cheapest plan is $9/mo (10-day trial). Attribution is required. Ruled out.

**Kroger Public APIs (via search index)** — [Products overview](https://developer.kroger.com/documentation/api-products/public/products/overview), [API Basics](https://developer.kroger.com/documentation/public/getting-started/apis), [FAQ](https://developer.kroger.com/support/faq)
- Described as "free Public APIs". You register an app to get a client ID and secret (OAuth2 client credentials). Products: 10,000 calls/day; Locations: 1,600/day per endpoint. "To return the price of a product, you must include the filter.locationId parameter", and the response includes regular and promo prices. The terms about storing and caching data were **not reviewed (unverified)**, and US Kroger stores only. A good choice if the theme is "ingredients I want to buy".

**Open Food Facts** — [API docs](https://openfoodfacts.github.io/openfoodfacts-server/api/), [Open Prices repo](https://github.com/openfoodfacts/open-prices), [Open Prices API.md](https://github.com/openfoodfacts/open-prices/blob/main/API.md)
- Reads need no auth, only a custom User-Agent. Limits are 15 product reads and 10 searches per minute per IP ("not for search-as-you-type"). Data is under ODbL; images are under CC BY-SA. The barcode is a stable ID. Open Prices is a separate project of crowdsourced prices under ODbL, and "you can explore the data without an account". Read endpoints and coverage are **unverified**; expect sparse US data.

### Board games, comics, collectibles

**BoardGameGeek XML API** — [Using the XML API (via search index)](https://boardgamegeek.com/using_the_xml_api), [Registration thread (via search index)](https://boardgamegeek.com/thread/3525319/registration-to-use-the-xml-api-and-obtain-soon-to)
- **Changed in 2025.** You must register an app at boardgamegeek.com/applications, wait for approval, then send `Authorization: Bearer <token>`. Unauthenticated requests reportedly began failing with 401 around Oct 31, 2025 (forum report). The license is "strictly non-commercial". Responses are XML only, so parse them with `xml.etree`. Rate limits are **unverified**. There are no prices.

**Comic Vine** — [comicvine.gamespot.com/api](https://comicvine.gamespot.com/api/)
- Requires a free key. Limits: 200 requests per resource per hour, plus "velocity detection". "strictly for non-commercial use only". Link back. Responses are XML or JSON. There are no prices.

**Scryfall (Magic: The Gathering)** — [API docs (via search index)](https://scryfall.com/docs/api), [Rate limits (via search index)](https://scryfall.com/docs/api/rate-limits)
- Needs no key. `/cards/search` is limited to 2 req/s, and other endpoints to 10 req/s. A 429 response blocks you for 30 seconds. "Scryfall only updates prices for cards once per day". Real card prices that work well for daily price snapshots. Other required headers and usage terms are **unverified**, because the page was not fetched directly.

**Pokémon TCG API** — [docs.pokemontcg.io](https://docs.pokemontcg.io/)
- **Deprecated.** "The Pokémon TCG API is deprecated". New registrations are closed. Existing keys work until March 1, 2027, and users are told to migrate to Scrydex. Ruled out.

### General products and barcodes

**UPCitemdb** — [Getting started](https://www.upcitemdb.com/wp/docs/main/development/getting-started/), [Rate limits](https://www.upcitemdb.com/wp/docs/main/development/api-rate-limits/)
- The free `/trial` endpoint needs no key. It allows "100 combined requests per day" (40 of them searches), at 6 requests a minute per IP. Items include `offers` with prices plus lowest and highest recorded prices. The quota is too small for anything beyond a demo.

**Best Buy** — [API docs](https://bestbuyapis.github.io/api-documentation/), [portal](https://developer.bestbuy.com/)
- Sign up with an email to get a key; it is activated through an emailed link. Returns `regularPrice`, `salePrice`, `onSale`, and `priceUpdateDate`. But the docs say "not to cache any content except on a temporary basis", which conflicts with saving price history. Music and movie data must offer purchase on BESTBUY.COM. Rate limits are not published, and whether personal email domains are accepted is **unverified**.

**eBay Browse API** — [Buy API requirements](https://developer.ebay.com/api-docs/buy/static/buy-requirements.html), [Browse overview (via search index)](https://developer.ebay.com/api-docs/buy/browse/overview.html), [Call limits (via search index)](https://developer.ebay.com/develop/get-started/api-call-limits)
- Production access needs an **eBay Partner Network** application, with a reply "Within 10 business days", plus a business-model review and signed contracts. "There is no guarantee… will be approved." Only sandbox access is realistic for a class project. Ruled out.

**Etsy Open API v3** — [developers.etsy.com/documentation](https://developers.etsy.com/documentation/)
- A "Personal App" (any app beyond your own shop) "go[es] through a deeper review process". Commercial access is reviewed manually. Approval time and rate limits are **unverified**. Ruled out for schedule risk.

**Amazon Product Advertising API / Creators API** — [Creators API intro (via search index)](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/introduction)
- Requires Amazon Associates acceptance and "at least 10 qualifying sales within the past 30 days". PA-API 5.0 is reported as deprecated in favor of the Creators API. Ruled out.

### Sample-data fallbacks

**DummyJSON** — [Products docs](https://dummyjson.com/docs/products)
- Needs no key. `/products/search?q=` returns `id`, `price`, `images`, and more. Writes are simulated: "Adding a new product will not add it into the server." Good for offline demos or tests. Prices are fake and never change.

**Fake Store API** — [fakestoreapi.com](https://fakestoreapi.com/)
- 20 products with price and image, plus a JWT login for testing. No search is documented. Less useful than DummyJSON.

---

## 4. Ruled out / not recommended

| Provider | Reason |
|---|---|
| Edamam | No free tier; $9/mo minimum ([source](https://developer.edamam.com/edamam-recipe-api)) |
| Spotify | Since Feb 2026, dev mode needs the owner to have Premium; 5 users; endpoints removed; no prices ([source](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)) |
| Pokémon TCG API | Deprecated; registrations closed; keys end Mar 1, 2027 ([source](https://docs.pokemontcg.io/)) |
| eBay Browse | Production needs EPN approval and contracts ([source](https://developer.ebay.com/api-docs/buy/static/buy-requirements.html)) |
| Amazon PA-API / Creators API | Needs 10 qualifying sales in 30 days (via search index) |
| Etsy | Manual review for apps beyond your own shop |
| Steam storefront | Undocumented / unofficial; use CheapShark or ITAD instead |
| Spoonacular (for saving) | 1-hour cache limit conflicts with saving items locally; only usable as live lookup ([source](https://spoonacular.com/food-api/pricing)) |
| Best Buy (for price history) | "not to cache any content except on a temporary basis" ([source](https://bestbuyapis.github.io/api-documentation/)) |
| Discogs prices | Marketplace pricing is Restricted Data; 6-hour staleness rule (via search index) |
| BoardGameGeek | Usable, but needs app approval and is XML-only; approval wait is a schedule risk |
| UPCitemdb | 100 requests/day free is too low |

---

## 5. Sources

- CheapShark: https://apidocs.cheapshark.com/
- IsThereAnyDeal: https://docs.isthereanydeal.com/
- Steam Web API terms: https://steamcommunity.com/dev/apiterms ; ISteamUser: https://partner.steamgames.com/doc/webapi/ISteamUser
- RAWG: https://rawg.io/apidocs
- IGDB: https://api-docs.igdb.com/
- Google Books: https://developers.google.com/books/docs/v1/using ; https://developers.google.com/books/docs/v1/reference/volumes ; https://developers.google.com/books/docs/v1/getting_started ; https://developers.google.com/books/terms
- Open Library: https://openlibrary.org/developers/api ; https://openlibrary.org/developers/licensing
- TMDB: https://developer.themoviedb.org/docs/getting-started ; https://developer.themoviedb.org/docs/rate-limiting ; https://www.themoviedb.org/api-terms-of-use ; https://developer.themoviedb.org/reference/movie-watch-providers
- OMDb: https://www.omdbapi.com/apikey.aspx
- TVmaze: https://www.tvmaze.com/api
- Trakt: https://developer.trakt.tv/docs/rate-limiting ; https://developer.trakt.tv/docs/api-use-policy ; https://docs.trakt.tv/docs/required-headers
- iTunes Search: https://performance-partners.apple.com/search-api
- Discogs: https://www.discogs.com/developers ; https://www.discogs.com/developers/resources/database/search-endpoint.html ; https://support.discogs.com/hc/en-us/articles/360009334593-API-Terms-of-Use
- MusicBrainz: https://musicbrainz.org/doc/MusicBrainz_API ; https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting
- Last.fm: https://www.last.fm/api ; https://www.last.fm/api/tos
- Spotify: https://developer.spotify.com/documentation/web-api/concepts/quota-modes ; https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide ; https://developer.spotify.com/terms
- Deezer: https://developers.deezer.com/api ; https://support.deezer.com/hc/en-gb/articles/360011538897-Deezer-FAQs-For-Developers
- TheMealDB: https://www.themealdb.com/api.php
- Spoonacular: https://spoonacular.com/food-api/pricing
- Edamam: https://developer.edamam.com/edamam-recipe-api
- Kroger: https://developer.kroger.com/documentation/api-products/public/products/overview ; https://developer.kroger.com/documentation/public/getting-started/apis ; https://developer.kroger.com/support/faq
- Open Food Facts: https://openfoodfacts.github.io/openfoodfacts-server/api/ ; https://github.com/openfoodfacts/open-prices ; https://github.com/openfoodfacts/open-prices/blob/main/API.md
- BoardGameGeek: https://boardgamegeek.com/using_the_xml_api ; https://boardgamegeek.com/thread/3525319/registration-to-use-the-xml-api-and-obtain-soon-to ; https://boardgamegeek.com/thread/3600185/heads-up-bgg-now-requiring-authorization-tokens-fo
- Comic Vine: https://comicvine.gamespot.com/api/
- Scryfall: https://scryfall.com/docs/api ; https://scryfall.com/docs/api/rate-limits
- Pokémon TCG API: https://docs.pokemontcg.io/
- UPCitemdb: https://www.upcitemdb.com/wp/docs/main/development/getting-started/ ; https://www.upcitemdb.com/wp/docs/main/development/api-rate-limits/
- Best Buy: https://bestbuyapis.github.io/api-documentation/ ; https://developer.bestbuy.com/
- eBay: https://developer.ebay.com/api-docs/buy/static/buy-requirements.html ; https://developer.ebay.com/api-docs/buy/browse/overview.html ; https://developer.ebay.com/develop/get-started/api-call-limits
- Etsy: https://developers.etsy.com/documentation/
- Amazon Creators API: https://affiliate-program.amazon.com/creatorsapi/docs/en-us/introduction
- DummyJSON: https://dummyjson.com/docs/products
- Fake Store API: https://fakestoreapi.com/
