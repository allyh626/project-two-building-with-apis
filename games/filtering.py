"""Search, filter and sort a user's saved games. Shared by My games and (later) the API.

Nothing here calls a provider: it works only on locally saved data. Values that aren't valid
choices are ignored rather than reported, so a hand-edited query string never fails.
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db.models import Case, F, FloatField, IntegerField, Q, Value, When
from django.db.models.functions import Cast, Lower, Round
from django.utils.http import urlencode

from .models import Collection, SavedGame, validate_rating

MAX_SEARCH_LENGTH = 100

# The share of retail saved, 0 when the game isn't below retail. Sorts like discount_percent.
DISCOUNT = Case(
    When(
        game__retail_price__gt=0,
        game__current_price__lt=F("game__retail_price"),
        then=(
            Cast(F("game__retail_price") - F("game__current_price"), FloatField())
            / Cast(F("game__retail_price"), FloatField())
        ),
    ),
    default=Value(0.0),
    output_field=FloatField(),
)

# Each tab's sorts: (label, order_by() arguments). The first is the tab's default. Every order
# ends in "-pk" so games that tie keep a stable place across pages.
SORTS = {
    SavedGame.State.WISHLIST: {
        "priority": ("Priority", [F("priority").desc(), "-date_added", "-pk"]),
        "price": ("Price, low to high", ["game__current_price", Lower("game__title"), "-pk"]),
        "discount": ("Discount", [F("discount").desc(), "game__current_price", "-pk"]),
        "title": ("Title", [Lower("game__title"), "-pk"]),
        "added": ("Date added", ["-date_added", "-pk"]),
    },
    SavedGame.State.OBTAINED: {
        "rating": ("Rating", [F("rating").desc(nulls_last=True), "-date_obtained", "-pk"]),
        "title": ("Title", [Lower("game__title"), "-pk"]),
        "obtained": ("Date obtained", ["-date_obtained", "-pk"]),
    },
}

# The minimum ratings the obtained filter offers. Any valid rating is accepted from a URL.
MIN_RATING_CHOICES = ["4.5", "4.0", "3.5", "3.0", "2.0", "1.0"]

# The keys that narrow the list (sort and page only reorder or move through it).
FILTER_KEYS = ("q", "collection", "priority", "on_sale", "near_low", "status", "min_rating")


@dataclass
class SavedGameQuery:
    """The filtered, sorted games, plus the cleaned values that produced them.

    `params` holds only valid, non-default values (the tab always), ready for query_string().
    """

    tab: str
    sort: str
    games: object
    params: dict = field(default_factory=dict)

    @property
    def is_filtered(self):
        return any(key in self.params for key in FILTER_KEYS)

    @property
    def sort_choices(self):
        return [(key, label) for key, (label, _) in SORTS[self.tab].items()]


def in_cents(path):
    """A price as a whole number of cents. SQLite stores decimals as floating point, so prices
    are compared in cents to keep the 10% boundary exact."""
    return Round(F(path) * 100, output_field=IntegerField())


def clean_id(value):
    """A short string of ASCII digits as an int, else None. str.isdigit() alone would accept
    "²", which int() and the database reject."""
    if value and len(value) <= 10 and value.isascii() and value.isdecimal():
        return int(value)
    return None


def clean_rating(value):
    """A valid half-step rating as "4.0"-style text, else None."""
    try:
        rating = Decimal(value)
        validate_rating(rating)
    except InvalidOperation, ValidationError:
        return None
    return f"{rating:.1f}"


def filter_saved_games(user, params):
    """The user's saved games on one tab, searched, filtered and sorted by `params` (a
    QueryDict or dict of strings: tab, q, collection, priority, on_sale, near_low, status,
    min_rating, sort)."""
    tab = params.get("tab")
    if tab not in SavedGame.State.values:
        tab = SavedGame.State.WISHLIST
    games = SavedGame.objects.filter(user=user, state=tab)
    cleaned = {"tab": tab}

    q = params.get("q", "")[:MAX_SEARCH_LENGTH].strip()
    if q:
        games = games.filter(Q(game__title__icontains=q) | Q(notes__icontains=q))
        cleaned["q"] = q

    collection = clean_id(params.get("collection", ""))
    if collection and Collection.objects.filter(user=user, pk=collection).exists():
        games = games.filter(collections__pk=collection)
        cleaned["collection"] = collection

    if tab == SavedGame.State.WISHLIST:
        priority = clean_id(params.get("priority", ""))
        if priority in SavedGame.Priority.values:
            games = games.filter(priority=priority)
            cleaned["priority"] = priority
        if params.get("on_sale"):
            games = games.filter(game__current_price__lt=F("game__retail_price"))
            cleaned["on_sale"] = True
        if params.get("near_low"):
            # At or below the historical low, or at most 10% above it: price * 10 <= low * 11.
            games = games.alias(
                price_tenfold=in_cents("game__current_price") * 10,
                low_elevenfold=in_cents("game__historical_low") * 11,
            ).filter(game__historical_low__isnull=False, price_tenfold__lte=F("low_elevenfold"))
            cleaned["near_low"] = True
    else:
        status = params.get("status")
        if status in SavedGame.CompletionStatus.values:
            games = games.filter(completion_status=status)
            cleaned["status"] = status
        min_rating = clean_rating(params.get("min_rating", ""))
        if min_rating:
            games = games.filter(rating__gte=Decimal(min_rating))
            cleaned["min_rating"] = min_rating

    sorts = SORTS[tab]
    default_sort = next(iter(sorts))
    sort = params.get("sort")
    if sort not in sorts:
        sort = default_sort
    if sort != default_sort:
        cleaned["sort"] = sort
    if sort == "discount":
        games = games.alias(discount=DISCOUNT)
    games = games.order_by(*sorts[sort][1])

    return SavedGameQuery(tab=tab, sort=sort, games=games, params=cleaned)


def query_string(params, **changes):
    """The cleaned values as a query string, with `changes` applied (None drops a key)."""
    merged = {**params, **changes}
    return urlencode(
        {key: "1" if value is True else value for key, value in merged.items() if value is not None}
    )
