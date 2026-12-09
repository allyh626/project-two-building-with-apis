"""Models for GameWish."""

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from . import stores

# "Near all-time low" means at most this many times the historical low (10% above it).
NEAR_LOW_FACTOR = Decimal("1.10")

RATING_MESSAGE = "Rating must be from 0.5 to 5.0 in steps of 0.5."


def validate_rating(value):
    """A rating is 0.5 to 5.0 in half-star steps."""
    if value is None:
        return
    if not Decimal("0.5") <= value <= Decimal("5.0") or (value * 2) % 1 != 0:
        raise ValidationError(RATING_MESSAGE, code="invalid_rating")


class Game(models.Model):
    """One PC game, shared by every user who saves it.

    The latest cheapest deal is stored here so list filters and sorts need no subqueries.
    """

    class LowSource(models.TextChoices):
        ITAD = "itad", "IsThereAnyDeal"
        CHEAPSHARK = "cheapshark", "CheapShark"

    cheapshark_id = models.CharField(max_length=20, unique=True)
    steam_app_id = models.CharField(max_length=20, blank=True)
    # Blank until the game is matched to IsThereAnyDeal; matching is retried later.
    itad_id = models.CharField(max_length=64, blank=True)
    title = models.CharField(max_length=255)
    thumbnail = models.URLField(max_length=500, blank=True)
    current_price = models.DecimalField(max_digits=8, decimal_places=2)
    retail_price = models.DecimalField(max_digits=8, decimal_places=2)
    current_store_id = models.CharField(max_length=10)
    current_deal_id = models.CharField(max_length=200)
    price_updated_at = models.DateTimeField()
    # The lowest price the game has ever had, and which provider said so. Null when unknown.
    historical_low = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    historical_low_date = models.DateTimeField(null=True, blank=True)
    historical_low_source = models.CharField(max_length=10, choices=LowSource, blank=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title

    @property
    def store_name(self):
        return stores.store_name(self.current_store_id)

    @property
    def buy_url(self):
        return stores.buy_url(self.current_deal_id)

    @property
    def discount_percent(self):
        """Whole-percent discount from retail, 0 when the game isn't below retail."""
        if self.retail_price <= 0 or self.current_price >= self.retail_price:
            return 0
        saving = (self.retail_price - self.current_price) / self.retail_price * 100
        percent = int(saving.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        # Only a free game is 100% off, however close a cheap one rounds.
        return min(percent, 99) if self.current_price > 0 else percent

    @property
    def low_badge(self):
        """ "all_time" at or below the historical low, "near" up to 10% above it, else ""."""
        if self.historical_low is None or self.current_price is None:
            return ""
        if self.current_price <= self.historical_low:
            return "all_time"
        if self.current_price <= self.historical_low * NEAR_LOW_FACTOR:
            return "near"
        return ""

    @property
    def price_change(self):
        """The latest snapshot's price minus the one before it, or None with fewer than two.
        Uses prefetched snapshots when the list view prefetched them."""
        recent = self.snapshots.all()[:2]
        if len(recent) < 2:
            return None
        return recent[0].price - recent[1].price

    def price_history(self):
        """Snapshots newest first, each with `change` set to its price minus the previous
        snapshot's (None on the oldest, which has nothing to compare with)."""
        snapshots = list(self.snapshots.all())
        for newer, older in zip(snapshots, snapshots[1:], strict=False):
            newer.change = newer.price - older.price
        if snapshots:
            snapshots[-1].change = None
        return snapshots


class PriceSnapshot(models.Model):
    """The cheapest deal across stores for a Game at one moment."""

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="snapshots")
    price = models.DecimalField(max_digits=8, decimal_places=2)
    retail_price = models.DecimalField(max_digits=8, decimal_places=2)
    store_id = models.CharField(max_length=10)
    deal_id = models.CharField(max_length=200)
    fetched_at = models.DateTimeField()

    class Meta:
        ordering = ["-fetched_at", "-pk"]
        get_latest_by = ["fetched_at", "pk"]

    def __str__(self):
        return f"{self.game} ${self.price} at {self.fetched_at:%Y-%m-%d %H:%M}"

    @property
    def store_name(self):
        return stores.store_name(self.store_id)


# The fields a state change sets. Only these are saved, so a change never writes back notes
# loaded before someone else edited them.
STATE_FIELDS = ["state", "priority", "rating", "completion_status", "date_obtained"]


class SavedGame(models.Model):
    """One user's record of one game, on their wishlist or obtained."""

    class State(models.TextChoices):
        WISHLIST = "wishlist", "Wishlist"
        OBTAINED = "obtained", "Obtained"

    class Priority(models.IntegerChoices):
        HIGH = 3, "High"
        MEDIUM = 2, "Medium"
        LOW = 1, "Low"

    class CompletionStatus(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        ABANDONED = "abandoned", "Abandoned"
        ENDLESS = "endless", "Endless"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_games"
    )
    game = models.ForeignKey(Game, on_delete=models.PROTECT, related_name="saved_by")
    state = models.CharField(max_length=10, choices=State, default=State.WISHLIST)
    notes = models.TextField(blank=True, default="")
    # Wishlist games only: null once a game is obtained.
    priority = models.PositiveSmallIntegerField(
        choices=Priority, default=Priority.MEDIUM, null=True, blank=True
    )
    # Obtained games only: an optional rating, a completion status and the date obtained.
    rating = models.DecimalField(
        max_digits=2, decimal_places=1, null=True, blank=True, validators=[validate_rating]
    )
    completion_status = models.CharField(max_length=12, choices=CompletionStatus, blank=True)
    date_obtained = models.DateTimeField(null=True, blank=True)
    date_added = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-priority", "-date_added"]
        constraints = [
            models.UniqueConstraint(fields=["user", "game"], name="unique_saved_game_per_user"),
            # Priority belongs to wishlist games; rating, status and obtained date to obtained
            # games. Rating stays optional on obtained games.
            models.CheckConstraint(
                condition=(
                    models.Q(
                        state="wishlist",
                        priority__isnull=False,
                        rating__isnull=True,
                        completion_status="",
                        date_obtained__isnull=True,
                    )
                    | models.Q(
                        models.Q(state="obtained")
                        & models.Q(priority__isnull=True)
                        & ~models.Q(completion_status="")
                        & models.Q(date_obtained__isnull=False)
                    )
                ),
                name="saved_game_fields_match_state",
                violation_error_message="These details don't match the game's state.",
            ),
        ]

    def __str__(self):
        return f"{self.game} ({self.get_state_display()}) for {self.user}"

    @property
    def is_obtained(self):
        return self.state == self.State.OBTAINED

    @property
    def rating_half_stars(self):
        """The rating as a count of half stars (3.5 is 7), or 0 when unrated."""
        return int(self.rating * 2) if self.rating is not None else 0

    def clean(self):
        """Each state allows only its own fields. Errors name the field at fault."""
        super().clean()
        errors = {}
        if self.is_obtained:
            if self.priority is not None:
                errors["priority"] = "Obtained games have no priority."
            if not self.completion_status:
                errors["completion_status"] = "Choose a completion status."
        else:
            if self.priority is None:
                errors["priority"] = "Choose a priority."
            if self.rating is not None:
                errors["rating"] = "Only obtained games can be rated."
            if self.completion_status:
                errors["completion_status"] = "Only obtained games have a completion status."
            if self.date_obtained is not None:
                errors["date_obtained"] = "Only obtained games have an obtained date."
        if errors:
            raise ValidationError(errors)

    def mark_obtained(self):
        """Move a wishlist game to Obtained: "Not started", obtained now, no priority.
        Notes are kept. Returns False, changing nothing, when it is already obtained."""
        if self.is_obtained:
            return False
        self.state = self.State.OBTAINED
        self.priority = None
        self.rating = None
        self.completion_status = self.CompletionStatus.NOT_STARTED
        self.date_obtained = timezone.now()
        self.save(update_fields=STATE_FIELDS)
        return True

    def mark_wishlist(self):
        """Move an obtained game back to the wishlist: Medium priority, and no rating, status
        or obtained date. Notes are kept. Returns False, changing nothing, when it is already on
        the wishlist."""
        if not self.is_obtained:
            return False
        self.state = self.State.WISHLIST
        self.priority = self.Priority.MEDIUM
        self.rating = None
        self.completion_status = ""
        self.date_obtained = None
        self.save(update_fields=STATE_FIELDS)
        return True


class Collection(models.Model):
    """A user's own named group of saved games, in either state. Deleting it leaves the games
    saved: only the collection and its links go."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="collections"
    )
    name = models.CharField(max_length=60)
    saved_games = models.ManyToManyField(SavedGame, related_name="collections", blank=True)

    class Meta:
        ordering = [Lower("name"), "pk"]
        constraints = [
            # Case doesn't make a different name: "Co-op" and "co-op" would be confusing.
            models.UniqueConstraint(Lower("name"), "user", name="unique_collection_name_per_user"),
        ]

    def __str__(self):
        return self.name
