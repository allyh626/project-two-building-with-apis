"""The JSON API under /api/: the same data and actions as the pages, for the logged-in user.

Views stay thin: saving, refreshing, state changes and filtering are the shared functions the
pages use. Every queryset is the request user's, so another user's record is a 404.
"""

import logging
import math

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import exceptions, mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.reverse import reverse
from rest_framework.views import APIView
from rest_framework.views import exception_handler as drf_exception_handler

from . import filtering, services, wishlist
from .forms import DUPLICATE_COLLECTION_NAME
from .models import Collection, SavedGame
from .serializers import (
    CollectionSerializer,
    GameSearchResultSerializer,
    PriceSnapshotSerializer,
    SavedGameCreateSerializer,
    SavedGameSerializer,
)
from .views import MAX_QUERY_LENGTH, mark_saved_results, refresh_messages

logger = logging.getLogger(__name__)


def exception_handler(exc, context):
    """DRF's handler, plus: a provider failure is a 503 whose `detail` is the same plain message
    the pages show. Only CheapShark failures get here: an ITAD failure never stops an action."""
    if isinstance(exc, services.ApiError):
        logger.warning("Provider failure in the API: %s %s", exc, exc.detail)
        return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return drf_exception_handler(exc, context)


class SavedGameViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = SavedGameSerializer

    def get_queryset(self):
        if self.action == "list":
            # The same search, filters and sort as My games (?tab=wishlist|obtained&q=...).
            games = filtering.filter_saved_games(self.request.user, self.request.query_params)
            games = games.games
        else:
            games = SavedGame.objects.filter(user=self.request.user)
        return games.select_related("game").prefetch_related("collections", "game__snapshots")

    def create(self, request):
        """Save a game from its CheapShark ID, through the same path as the Browse page."""
        incoming = SavedGameCreateSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        try:
            result = wishlist.save_game(request.user, incoming.validated_data["cheapshark_id"])
        except (wishlist.InvalidGameId, wishlist.AlreadySaved, services.NotListed) as exc:
            # The ID itself is the problem, not a provider outage.
            raise serializers.ValidationError({"cheapshark_id": [str(exc)]}) from exc
        except IntegrityError as exc:
            logger.exception("API save of game %r hit a write conflict", request.data)
            raise Conflict() from exc
        saved = self.get_queryset().get(pk=result.saved_game.pk)
        data = self.get_serializer(saved).data
        if result.warning:
            # IsThereAnyDeal failed: the game is saved, with CheapShark's lowest price instead.
            data["warning"] = result.warning
        location = reverse("api:saved-game-detail", args=[saved.pk], request=request)
        return Response(data, status=status.HTTP_201_CREATED, headers={"Location": location})

    def saved_game_response(self, saved, status_code=status.HTTP_200_OK, **extra):
        """The saved game as the API shows it, read again so prices and history are current."""
        saved = self.get_queryset().get(pk=saved.pk)
        return Response({**self.get_serializer(saved).data, **extra}, status=status_code)

    @action(detail=True, methods=["post"])
    def obtain(self, request, pk=None):
        """Move a wishlist game to Obtained ("Not started", no priority). Notes and collections
        are kept."""
        saved = self.get_object()
        if not saved.mark_obtained():
            return already_in_state(f"{saved.game.title} is already obtained.")
        return self.saved_game_response(saved)

    @action(detail=True, methods=["post"])
    def unobtain(self, request, pk=None):
        """Move an obtained game back to the wishlist (Medium priority). Its rating, status and
        obtained date are cleared; notes and collections are kept."""
        saved = self.get_object()
        if not saved.mark_wishlist():
            return already_in_state(f"{saved.game.title} is already on your wishlist.")
        return self.saved_game_response(saved)

    @action(detail=True, methods=["post"], url_path="refresh-price")
    def refresh_price(self, request, pk=None):
        """Refresh the game's price from CheapShark, at most once every 15 minutes. The answer
        is the saved game, plus whether its price changed and any warnings."""
        saved = self.get_object()
        result = wishlist.refresh_prices([saved.game])
        found = refresh_messages(result, single=True)
        warnings = [text for level, text in found if level == messages.WARNING]
        if result.skipped:
            # The skip message comes first. An ITAD warning can follow it when another refresh
            # wrote the game while this one was calling the providers.
            wait = math.ceil((result.retry_at - timezone.now()).total_seconds())
            return Response(
                {"detail": warnings[0], "retry_at": result.retry_at, "warnings": warnings[1:]},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(max(wait, 1))},
            )
        return self.saved_game_response(saved, changed=bool(result.changed), warnings=warnings)

    @action(detail=True, methods=["get"], url_path="price-history")
    def price_history(self, request, pk=None):
        """The saved game's price history, newest first."""
        saved = self.get_object()
        page = self.paginate_queryset(saved.game.snapshots.all())
        return self.get_paginated_response(PriceSnapshotSerializer(page, many=True).data)


class Conflict(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "That game couldn't be saved just now. Please try again."
    default_code = "conflict"


def already_in_state(text):
    return Response({"detail": text}, status=status.HTTP_409_CONFLICT)


class CollectionViewSet(viewsets.ModelViewSet):
    serializer_class = CollectionSerializer

    def get_queryset(self):
        return Collection.objects.filter(user=self.request.user).prefetch_related("saved_games")

    def perform_create(self, serializer):
        save_collection(serializer, user=self.request.user)

    def perform_update(self, serializer):
        save_collection(serializer)


def save_collection(serializer, **extra):
    """Two requests at once can both pass the duplicate-name check, so the unique constraint can
    still refuse the second: report that as the same validation error."""
    try:
        with transaction.atomic():
            serializer.save(**extra)
    except IntegrityError as exc:
        raise serializers.ValidationError({"name": [DUPLICATE_COLLECTION_NAME]}) from exc


class GameSearchView(APIView):
    """Live CheapShark search by title (?q=), at most 20 results, each marked with the user's
    saved game when they have one."""

    def get(self, request):
        query = request.query_params.get("q", "")[:MAX_QUERY_LENGTH].strip()
        if not query:
            raise serializers.ValidationError({"q": ["Enter a game title to search for."]})
        results = services.search_games(query)
        mark_saved_results(request.user, results)
        return Response({"results": GameSearchResultSerializer(results, many=True).data})
