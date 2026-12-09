"""Serializers for the JSON API under /api/. Every queryset they offer is the request user's."""

import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import exceptions, serializers, status

from . import stores
from .forms import DUPLICATE_COLLECTION_NAME
from .models import Collection, Game, PriceSnapshot, SavedGame


class GameSerializer(serializers.ModelSerializer):
    """A game's shared details and latest cheapest deal. Read-only: prices come from CheapShark
    (and the historical low from IsThereAnyDeal or CheapShark), never from a client."""

    store_id = serializers.CharField(source="current_store_id")
    store_name = serializers.CharField()
    deal_id = serializers.CharField(source="current_deal_id")
    buy_url = serializers.CharField()
    discount_percent = serializers.IntegerField()
    low_badge = serializers.CharField()
    price_change = serializers.DecimalField(max_digits=8, decimal_places=2, allow_null=True)

    class Meta:
        model = Game
        fields = [
            "cheapshark_id",
            "steam_app_id",
            "itad_id",
            "title",
            "thumbnail",
            "current_price",
            "retail_price",
            "discount_percent",
            "store_id",
            "store_name",
            "deal_id",
            "buy_url",
            "price_updated_at",
            "price_change",
            "historical_low",
            "historical_low_date",
            "historical_low_source",
            "low_badge",
        ]
        read_only_fields = fields


class UserCollectionsField(serializers.PrimaryKeyRelatedField):
    """A collection ID that must be one of the request user's: another user's ID is rejected
    like any unknown one."""

    def get_queryset(self):
        return Collection.objects.filter(user=self.context["request"].user)


class StateChanged(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This game changed state while you were editing it. Reload it and try again."
    default_code = "state_changed"


class SavedGameSerializer(serializers.ModelSerializer):
    """One of the user's saved games. State changes only through the obtain and unobtain
    actions, so `state` and the dates are read-only here."""

    game = GameSerializer(read_only=True)
    collections = UserCollectionsField(many=True, required=False)

    class Meta:
        model = SavedGame
        fields = [
            "id",
            "game",
            "state",
            "priority",
            "rating",
            "completion_status",
            "notes",
            "collections",
            "date_added",
            "date_obtained",
        ]
        read_only_fields = ["state", "date_added", "date_obtained"]

    def validate(self, attrs):
        """Each state allows only its own fields: check the update against the model's rules
        (SavedGame.clean), so a broken rule is a 400 naming the field, never a database error.
        The rating's half steps are checked by the field's own validate_rating."""
        if self.instance is not None:
            updated = copy.copy(self.instance)
            for name, value in attrs.items():
                if name != "collections":
                    setattr(updated, name, value)
            try:
                updated.clean()
            except DjangoValidationError as exc:
                raise serializers.ValidationError(exc.message_dict) from exc
        return attrs

    def update(self, instance, validated_data):
        """Save only the fields sent, so an update never writes back a state, priority or date
        that an obtain or unobtain changed in the meantime. If that change makes these fields
        break the state rules, the check constraint refuses them: report a conflict."""
        collections = validated_data.pop("collections", None)
        for name, value in validated_data.items():
            setattr(instance, name, value)
        try:
            with transaction.atomic():
                instance.save(update_fields=list(validated_data))
                if collections is not None:
                    instance.collections.set(collections)
        except IntegrityError as exc:
            raise StateChanged() from exc
        return instance


class SavedGameCreateSerializer(serializers.Serializer):
    """Saving a game takes only its CheapShark game ID: the server fetches the title, price and
    other details itself, so a client can't supply its own."""

    cheapshark_id = serializers.CharField(max_length=20)


class PriceSnapshotSerializer(serializers.ModelSerializer):
    store_name = serializers.CharField(read_only=True)

    class Meta:
        model = PriceSnapshot
        fields = ["price", "retail_price", "store_id", "store_name", "deal_id", "fetched_at"]
        read_only_fields = fields


class CollectionSerializer(serializers.ModelSerializer):
    """One of the user's collections. Games are added to it from the saved game's side
    (`collections` on a saved game), so its `saved_games` list is read-only."""

    saved_games = serializers.PrimaryKeyRelatedField(many=True, read_only=True)

    class Meta:
        model = Collection
        fields = ["id", "name", "saved_games"]

    def validate_name(self, name):
        # The user isn't a serializer field, so DRF skips the per-user unique constraint: check
        # it here, ignoring case as the constraint does (like CollectionForm.clean_name).
        taken = Collection.objects.filter(user=self.context["request"].user, name__iexact=name)
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if taken.exists():
            raise serializers.ValidationError(DUPLICATE_COLLECTION_NAME, code="duplicate_name")
        return name


class SavedStateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedGame
        fields = ["id", "state"]


class GameSearchResultSerializer(serializers.Serializer):
    """One live CheapShark search result. `saved_game` is the user's record of it, or null when
    they haven't saved it: save it by POSTing its `id` as `cheapshark_id`."""

    id = serializers.CharField()
    steam_app_id = serializers.CharField()
    title = serializers.CharField()
    thumbnail = serializers.CharField()
    cheapest = serializers.DecimalField(max_digits=8, decimal_places=2)
    deal_id = serializers.CharField()
    buy_url = serializers.SerializerMethodField()
    saved_game = SavedStateSerializer(source="saved", allow_null=True)

    def get_buy_url(self, result):
        return stores.buy_url(result["deal_id"])
