import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from . import services

logger = logging.getLogger(__name__)

SAVED_GAMES_UNAFFECTED = "Your saved games are unaffected."
MAX_QUERY_LENGTH = 100


@login_required
def my_games(request):
    return render(request, "games/my_games.html")


@login_required
def browse(request):
    query = request.GET.get("q", "")[:MAX_QUERY_LENGTH].strip()
    results = []
    search_failed = False
    if query:
        try:
            results = services.search_games(query)
        except services.ApiError as exc:
            logger.warning(
                "CheapShark search for %r failed: %s %s", query, exc, exc.detail, exc_info=True
            )
            messages.error(request, f"{exc} {SAVED_GAMES_UNAFFECTED}")
            search_failed = True
    context = {"query": query, "results": results, "search_failed": search_failed}
    return render(request, "games/browse.html", context)
