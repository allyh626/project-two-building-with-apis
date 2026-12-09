import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import dateformat, timezone
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from . import filtering, services, wishlist
from .forms import (
    DUPLICATE_COLLECTION_NAME,
    CollectionForm,
    ObtainedDetailsForm,
    WishlistDetailsForm,
)
from .models import Collection, Game, SavedGame

logger = logging.getLogger(__name__)

SAVED_GAMES_UNAFFECTED = "Your saved games are unaffected."
MAX_QUERY_LENGTH = 100
PAGE_SIZE = 10


# The session remembers each tab's last query string, so returning from a game's detail page
# (or after a refresh or removal) shows the same search, filters, sort and page.
REMEMBERED_QUERIES = "my_games_queries"
# The filters inside the Filters dropdown, counted on its button.
DROPDOWN_FILTERS = ("priority", "on_sale", "near_low", "status", "min_rating")


@login_required
def my_games(request):
    query = filtering.filter_saved_games(request.user, request.GET)
    tab, params = query.tab, query.params
    counts = SavedGame.objects.filter(user=request.user).aggregate(
        wishlist=Count("pk", filter=Q(state=SavedGame.State.WISHLIST)),
        obtained=Count("pk", filter=Q(state=SavedGame.State.OBTAINED)),
    )
    saved_games = query.games.select_related("game").prefetch_related("collections")
    if tab == SavedGame.State.WISHLIST:
        # The change badge compares each game's two latest snapshots: fetch them in one query.
        saved_games = saved_games.prefetch_related("game__snapshots")
    # get_page() shows the first page for a page that isn't a number, and the last for one
    # past the end, so a stale or hand-edited link never fails.
    page = Paginator(saved_games, PAGE_SIZE).get_page(request.GET.get("page"))
    remember_query(request, tab, filtering.query_string(params, page=page_param(page)))
    # Each collection's count is of its games on the open tab. Meta.ordering is ignored in
    # aggregate queries, so the order is given again.
    collections = list(
        Collection.objects.filter(user=request.user)
        .annotate(game_count=Count("saved_games", filter=Q(saved_games__state=tab)))
        .order_by(*Collection._meta.ordering)
    )
    for collection in collections:
        collection.filter_query = filtering.query_string(params, collection=collection.pk)
    context = {
        "tab": tab,
        "query": query,
        "counts": counts,
        "tab_total": counts[tab],
        "page": page,
        "page_links": page_links(page, params),
        "collections": collections,
        "all_collections_query": filtering.query_string(params, collection=None),
        "clear_query": filtering.query_string({"tab": tab, "sort": params.get("sort")}),
        "dropdown_filter_count": sum(key in params for key in DROPDOWN_FILTERS),
        "priority_choices": SavedGame.Priority.choices,
        "status_choices": SavedGame.CompletionStatus.choices,
        "min_rating_choices": filtering.MIN_RATING_CHOICES,
    }
    return render(request, "games/my_games.html", context)


def page_param(page):
    """The page number for a query string: left out for page 1."""
    return page.number if page.number > 1 else None


def page_links(page, params):
    """Links to nearby pages, each keeping the search, filters and sort: (number, query) pairs,
    with (None, None) where pages are skipped, plus the previous and next pages' queries."""
    if page.paginator.num_pages < 2:
        return None
    numbers = page.paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1)
    return {
        "numbers": [
            (number, filtering.query_string(params, page=number))
            if isinstance(number, int)
            else (None, None)
            for number in numbers
        ],
        "previous": filtering.query_string(params, page=page.previous_page_number())
        if page.has_previous()
        else None,
        "next": filtering.query_string(params, page=page.next_page_number())
        if page.has_next()
        else None,
    }


def remember_query(request, tab, query):
    remembered = request.session.get(REMEMBERED_QUERIES, {})
    if remembered.get(tab) != query:
        request.session[REMEMBERED_QUERIES] = {**remembered, tab: query}


def my_games_url(request, state):
    """My games on the given tab, as the user last left it (search, filters, sort, page)."""
    query = request.session.get(REMEMBERED_QUERIES, {}).get(state) or urlencode({"tab": state})
    return f"{reverse('games:my_games')}?{query}"


@login_required
def saved_game_detail(request, pk):
    saved = get_object_or_404(SavedGame.objects.select_related("game"), pk=pk, user=request.user)
    form_class = ObtainedDetailsForm if saved.is_obtained else WishlistDetailsForm
    if request.method == "POST":
        form = form_class(request.POST, instance=saved)
        if form.is_valid():
            form.save()
            messages.success(request, f"Saved your changes to {saved.game.title}.")
            return redirect("games:saved_game_detail", pk=saved.pk)
    else:
        form = form_class(instance=saved)
    context = {"saved": saved, "form": form, "back_url": my_games_url(request, saved.state)}
    return render(request, "games/saved_game_detail.html", context)


@login_required
@require_POST
def obtain_saved_game(request, pk):
    """Move a wishlist game to Obtained. Nothing is lost, so no confirmation is needed."""
    saved = get_object_or_404(SavedGame.objects.select_related("game"), pk=pk, user=request.user)
    if saved.mark_obtained():
        messages.success(
            request,
            f"Marked {saved.game.title} as obtained. Add a rating and status below any time.",
        )
    else:
        messages.info(request, f"{saved.game.title} is already obtained.")
    return redirect("games:saved_game_detail", pk=saved.pk)


@login_required
def unobtain_saved_game(request, pk):
    """GET asks for confirmation, because the rating and status are cleared. POST moves the
    game back to the wishlist."""
    saved = get_object_or_404(SavedGame.objects.select_related("game"), pk=pk, user=request.user)
    if not saved.is_obtained:
        messages.info(request, f"{saved.game.title} is already on your wishlist.")
        return redirect("games:saved_game_detail", pk=saved.pk)
    if request.method == "POST":
        saved.mark_wishlist()
        messages.success(
            request, f"Moved {saved.game.title} back to your wishlist with Medium priority."
        )
        return redirect("games:saved_game_detail", pk=saved.pk)
    return render(request, "games/saved_game_confirm_unobtain.html", {"saved": saved})


@login_required
def saved_game_delete(request, pk):
    """GET asks for confirmation. POST removes only this SavedGame: the shared Game and its
    price history are kept."""
    saved = get_object_or_404(SavedGame.objects.select_related("game"), pk=pk, user=request.user)
    if request.method == "POST":
        title, state = saved.game.title, saved.state
        saved.delete()
        messages.success(request, f"Removed {title} from your list.")
        return redirect(my_games_url(request, state))
    return render(request, "games/saved_game_confirm_delete.html", {"saved": saved})


def safe_next(request, default):
    """The page to go back to: the request's own `next` when it is on this site, else default."""
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return default


@login_required
def collection_create(request):
    """Create a collection, then go back to where the user came from (My games by default)."""
    back = safe_next(request, reverse("games:my_games"))
    if request.method == "POST":
        form = CollectionForm(request.POST, user=request.user)
        if form.is_valid() and save_collection(form):
            collection = form.instance
            messages.success(request, f"Created the collection {collection.name}.")
            return redirect(back)
    else:
        form = CollectionForm(user=request.user)
    return render(request, "games/collection_form.html", {"form": form, "back": back})


@login_required
def collection_edit(request, pk):
    """Rename one of the user's collections."""
    collection = get_object_or_404(Collection, pk=pk, user=request.user)
    back = safe_next(request, reverse("games:my_games"))
    if request.method == "POST":
        form = CollectionForm(request.POST, instance=collection, user=request.user)
        if form.is_valid() and save_collection(form):
            messages.success(request, f"Renamed the collection to {collection.name}.")
            return redirect(back)
    else:
        form = CollectionForm(instance=collection, user=request.user)
    context = {"form": form, "collection": collection, "back": back}
    return render(request, "games/collection_form.html", context)


def save_collection(form):
    """Save a valid CollectionForm. Two requests at once can both pass the duplicate check, so
    the unique constraint can still refuse the second: report that as the same form error."""
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        if form.instance.pk:
            # The form already put the refused name on the instance: show the stored one.
            form.instance.refresh_from_db(fields=["name"])
        form.add_error("name", DUPLICATE_COLLECTION_NAME)
        return False
    return True


@login_required
def collection_delete(request, pk):
    """GET asks for confirmation. POST deletes only the collection and its links: the games in
    it stay saved."""
    collection = get_object_or_404(
        Collection.objects.annotate(game_count=Count("saved_games")), pk=pk, user=request.user
    )
    if request.method == "POST":
        name = collection.name
        collection.delete()
        messages.success(request, f"Deleted the collection {name}. Its games are still saved.")
        return redirect("games:my_games")
    return render(request, "games/collection_confirm_delete.html", {"collection": collection})


@login_required
@require_POST
def refresh_wishlist(request):
    """Refresh the prices of every game on the user's wishlist, then go back to My games."""
    games = list(
        Game.objects.filter(saved_by__user=request.user, saved_by__state=SavedGame.State.WISHLIST)
    )
    if not games:
        messages.info(request, "Your wishlist is empty, so there are no prices to refresh.")
    else:
        run_refresh(request, games, single=False)
    return redirect(my_games_url(request, SavedGame.State.WISHLIST))


@login_required
@require_POST
def refresh_saved_game(request, pk):
    """Refresh the price of one saved game, then go back to its detail page."""
    saved = get_object_or_404(SavedGame.objects.select_related("game"), pk=pk, user=request.user)
    run_refresh(request, [saved.game], single=True)
    return redirect("games:saved_game_detail", pk=saved.pk)


def run_refresh(request, games, *, single):
    """Run a refresh and report it through messages. A CheapShark failure changes nothing."""
    try:
        result = wishlist.refresh_prices(games)
    except services.ApiError as exc:
        logger.warning("CheapShark refresh failed: %s %s", exc, exc.detail, exc_info=True)
        messages.error(request, f"{exc} No prices were changed. {SAVED_GAMES_UNAFFECTED}")
        return
    for level, text in refresh_messages(result, single):
        messages.add_message(request, level, text)


def refresh_messages(result, single):
    """The messages that sum up a refresh, as (level, text) pairs."""
    found = []
    if result.refreshed:
        if single:
            game = result.refreshed[0]
            change = (
                f"It changed to ${game.current_price:.2f}."
                if result.changed
                else "No change since the last refresh."
            )
            found.append((messages.SUCCESS, f"Refreshed the price of {game.title}. {change}"))
        else:
            found.append(
                (
                    messages.SUCCESS,
                    f"Refreshed prices for {count_of(len(result.refreshed), 'game')} · "
                    f"{len(result.changed)} changed.",
                )
            )
    if result.skipped:
        retry = dateformat.format(timezone.localtime(result.retry_at), "g:i A")
        if single:
            what = f"{result.skipped[0].title}'s price was"
        elif not result.refreshed and not result.not_listed:
            what = "Prices were"
        else:
            what = f"{count_of(len(result.skipped), 'game')} skipped: their prices were"
        found.append(
            (
                messages.WARNING,
                f"{what} refreshed less than 15 minutes ago. Try again after {retry}.",
            )
        )
    if result.not_listed:
        titles = ", ".join(game.title for game in result.not_listed)
        their = "its price wasn't" if len(result.not_listed) == 1 else "their prices weren't"
        found.append(
            (messages.WARNING, f"CheapShark no longer lists {titles}, so {their} updated.")
        )
    if result.warning:
        found.append((messages.WARNING, result.warning))
    return found


def count_of(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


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
    mark_saved_results(request.user, results)
    context = {"query": query, "results": results, "search_failed": search_failed}
    return render(request, "games/browse.html", context)


@login_required
@require_POST
def save_game(request):
    query = request.POST.get("q", "")[:MAX_QUERY_LENGTH].strip()
    game_id = request.POST.get("game_id", "")
    try:
        result = wishlist.save_game(request.user, game_id)
    except wishlist.InvalidGameId as exc:
        messages.error(request, str(exc))
    except wishlist.AlreadySaved as exc:
        messages.info(request, link_to_saved_game(str(exc), exc.saved_game))
    except services.ApiError as exc:
        logger.warning(
            "CheapShark lookup for game %r failed: %s %s", game_id, exc, exc.detail, exc_info=True
        )
        messages.error(request, f"{exc} {SAVED_GAMES_UNAFFECTED}")
    except IntegrityError:
        logger.exception(
            "Saving game %r for user %s hit a write conflict", game_id, request.user.pk
        )
        messages.error(request, "That game couldn't be saved just now. Please try again.")
    else:
        saved = result.saved_game
        messages.success(
            request, link_to_saved_game(f"Saved {saved.game.title} to your wishlist.", saved)
        )
        if result.warning:
            messages.warning(request, result.warning)
    return redirect(browse_url(query))


def mark_saved_results(user, results):
    """Set result["saved"] to the user's SavedGame for each result they already saved, else None."""
    if not results:
        return
    saved_by_id = {
        saved.game.cheapshark_id: saved
        for saved in SavedGame.objects.filter(
            user=user, game__cheapshark_id__in=[result["id"] for result in results]
        ).select_related("game")
    }
    for result in results:
        result["saved"] = saved_by_id.get(result["id"])


def browse_url(query):
    url = reverse("games:browse")
    return f"{url}?{urlencode({'q': query})}" if query else url


def link_to_saved_game(text, saved):
    """A message with a link to the saved game. The text is escaped, the link kept."""
    url = reverse("games:saved_game_detail", args=[saved.pk])
    return format_html('{} <a class="link" href="{}">View it</a>', text, url)
