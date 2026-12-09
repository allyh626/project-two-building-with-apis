from datetime import timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from games.models import SavedGame
from games.tests.test_edit_remove import messages_of, saved_game_for


def test_transitions_set_and_clear_exactly_the_right_fields_and_keep_notes(logged_in_client):
    saved = saved_game_for()
    saved.priority = SavedGame.Priority.HIGH
    saved.notes = "Wait for under $10."
    saved.save()
    before = timezone.now()

    saved.mark_obtained()

    saved.refresh_from_db()
    assert saved.state == SavedGame.State.OBTAINED
    assert saved.priority is None
    assert saved.completion_status == SavedGame.CompletionStatus.NOT_STARTED
    assert saved.rating is None
    assert before <= saved.date_obtained <= timezone.now() + timedelta(seconds=1)
    assert saved.notes == "Wait for under $10."

    # Fill in the obtained-only fields, then move it back.
    saved.rating = Decimal("4.5")
    saved.completion_status = SavedGame.CompletionStatus.COMPLETED
    saved.save()

    saved.mark_wishlist()

    saved.refresh_from_db()
    assert saved.state == SavedGame.State.WISHLIST
    assert saved.priority == SavedGame.Priority.MEDIUM
    assert saved.rating is None
    assert saved.completion_status == ""
    assert saved.date_obtained is None
    assert saved.notes == "Wait for under $10."


@pytest.mark.parametrize(
    ("start", "bad_fields"),
    [
        ("obtained", {"priority": SavedGame.Priority.HIGH}),
        ("obtained", {"completion_status": ""}),
        ("obtained", {"date_obtained": None}),
        ("wishlist", {"priority": None}),
        ("wishlist", {"rating": Decimal("4.0")}),
        ("wishlist", {"completion_status": SavedGame.CompletionStatus.COMPLETED}),
        ("wishlist", {"date_obtained": timezone.now()}),
    ],
)
def test_the_database_rejects_fields_that_dont_belong_to_the_state(
    logged_in_client, start, bad_fields
):
    saved = saved_game_for()
    if start == "obtained":
        saved.mark_obtained()

    # Written straight to the database: no model validation runs, only the check constraint.
    with pytest.raises(IntegrityError), transaction.atomic():
        SavedGame.objects.filter(pk=saved.pk).update(**bad_fields)


@pytest.mark.parametrize("rating", ["0.5", "3.5", "5.0"])
def test_a_half_step_rating_from_half_a_star_to_five_is_accepted(logged_in_client, rating):
    saved = saved_game_for()
    saved.mark_obtained()
    saved.rating = Decimal(rating)

    saved.full_clean()


@pytest.mark.parametrize("rating", ["3.3", "0", "5.5"])
def test_a_rating_off_the_half_steps_or_outside_half_to_five_is_rejected(logged_in_client, rating):
    saved = saved_game_for()
    saved.mark_obtained()
    saved.rating = Decimal(rating)

    with pytest.raises(ValidationError) as caught:
        saved.full_clean()

    assert list(caught.value.message_dict) == ["rating"]
    assert caught.value.message_dict["rating"] == [
        "Rating must be from 0.5 to 5.0 in steps of 0.5."
    ]


def obtained_game(**fields):
    saved = saved_game_for(**fields)
    saved.mark_obtained()
    return saved


def detail_url(saved):
    return reverse("games:saved_game_detail", args=[saved.pk])


# --- Model rules -----------------------------------------------------------------------------


def test_a_transition_to_the_state_a_game_is_already_in_changes_nothing(logged_in_client):
    saved = obtained_game()
    SavedGame.objects.filter(pk=saved.pk).update(
        rating=Decimal("4.0"), completion_status=SavedGame.CompletionStatus.COMPLETED
    )
    saved.refresh_from_db()
    obtained_at = saved.date_obtained

    assert saved.mark_obtained() is False

    saved.refresh_from_db()
    assert (saved.rating, saved.completion_status, saved.date_obtained) == (
        Decimal("4.0"),
        SavedGame.CompletionStatus.COMPLETED,
        obtained_at,
    )
    wishlisted = saved_game_for(cheapshark_id="2", title="Celeste")
    wishlisted.priority = SavedGame.Priority.HIGH
    wishlisted.save()
    assert wishlisted.mark_wishlist() is False
    wishlisted.refresh_from_db()
    assert wishlisted.priority == SavedGame.Priority.HIGH


@pytest.mark.parametrize(
    ("start", "bad_fields", "field"),
    [
        ("obtained", {"priority": SavedGame.Priority.HIGH}, "priority"),
        ("obtained", {"completion_status": ""}, "completion_status"),
        ("wishlist", {"priority": None}, "priority"),
        ("wishlist", {"rating": Decimal("4.0")}, "rating"),
        ("wishlist", {"completion_status": "completed"}, "completion_status"),
        ("wishlist", {"date_obtained": timezone.now()}, "date_obtained"),
    ],
)
def test_model_validation_names_the_field_that_doesnt_belong_to_the_state(
    logged_in_client, start, bad_fields, field
):
    saved = obtained_game() if start == "obtained" else saved_game_for()
    for name, value in bad_fields.items():
        setattr(saved, name, value)

    with pytest.raises(ValidationError) as caught:
        saved.full_clean()

    assert field in caught.value.message_dict


# --- Mark obtained -------------------------------------------------------------------------


def test_mark_obtained_moves_the_game_and_says_so(logged_in_client):
    saved = saved_game_for()

    page = unescape(logged_in_client.get(detail_url(saved)).content.decode())
    response = logged_in_client.post(reverse("games:obtain_saved_game", args=[saved.pk]))

    assert "✓ Mark obtained" in page
    assert response.status_code == 302
    assert response["Location"] == detail_url(saved)
    saved.refresh_from_db()
    assert saved.state == SavedGame.State.OBTAINED
    assert messages_of(response) == [
        "Marked Hades as obtained. Add a rating and status below any time."
    ]


def test_mark_obtained_needs_a_post(logged_in_client):
    saved = saved_game_for()

    response = logged_in_client.get(reverse("games:obtain_saved_game", args=[saved.pk]))

    assert response.status_code == 405
    saved.refresh_from_db()
    assert saved.state == SavedGame.State.WISHLIST


def test_marking_an_obtained_game_again_keeps_its_details(logged_in_client):
    saved = obtained_game()
    SavedGame.objects.filter(pk=saved.pk).update(rating=Decimal("5.0"))

    response = logged_in_client.post(reverse("games:obtain_saved_game", args=[saved.pk]))

    saved.refresh_from_db()
    assert saved.rating == Decimal("5.0")
    assert messages_of(response) == ["Hades is already obtained."]


# --- Move back to the wishlist -------------------------------------------------------------


def test_moving_back_to_the_wishlist_needs_the_confirmation_page(logged_in_client):
    saved = obtained_game()
    SavedGame.objects.filter(pk=saved.pk).update(rating=Decimal("3.5"), notes="Loved it")
    url = reverse("games:unobtain_saved_game", args=[saved.pk])

    detail = logged_in_client.get(detail_url(saved)).content.decode()
    confirm_page = unescape(logged_in_client.get(url).content.decode())

    assert f'href="{url}"' in detail
    assert "Move Hades back to your wishlist?" in confirm_page
    assert "Its rating and completion status will be cleared." in confirm_page
    saved.refresh_from_db()
    assert (saved.state, saved.rating) == (SavedGame.State.OBTAINED, Decimal("3.5"))

    response = logged_in_client.post(url)

    assert response.status_code == 302
    assert response["Location"] == detail_url(saved)
    saved.refresh_from_db()
    assert saved.state == SavedGame.State.WISHLIST
    assert (saved.priority, saved.rating, saved.notes) == (
        SavedGame.Priority.MEDIUM,
        None,
        "Loved it",
    )
    assert messages_of(response) == ["Moved Hades back to your wishlist with Medium priority."]


def test_unobtaining_a_wishlist_game_changes_nothing(logged_in_client):
    saved = saved_game_for()
    SavedGame.objects.filter(pk=saved.pk).update(priority=SavedGame.Priority.HIGH)

    response = logged_in_client.post(reverse("games:unobtain_saved_game", args=[saved.pk]))

    assert response["Location"] == detail_url(saved)
    saved.refresh_from_db()
    assert saved.priority == SavedGame.Priority.HIGH
    assert messages_of(response) == ["Hades is already on your wishlist."]


@pytest.mark.parametrize(
    ("view", "method"),
    [
        ("games:obtain_saved_game", "post"),
        ("games:unobtain_saved_game", "get"),
        ("games:unobtain_saved_game", "post"),
    ],
)
def test_another_users_game_cannot_change_state(logged_in_client, view, method):
    other = get_user_model().objects.create_user(username="other", password="a-Strong-pass-123")
    theirs = obtained_game(username="other") if "unobtain" in view else saved_game_for("other")
    assert theirs.user == other

    response = getattr(logged_in_client, method)(reverse(view, args=[theirs.pk]))

    assert response.status_code == 404
    before = theirs.state
    theirs.refresh_from_db()
    assert theirs.state == before


# --- Obtained details form -----------------------------------------------------------------


def test_obtained_details_form_saves_rating_status_and_notes(logged_in_client):
    saved = obtained_game()

    page = unescape(logged_in_client.get(detail_url(saved)).content.decode())
    response = logged_in_client.post(
        detail_url(saved),
        {"rating": "4.5", "completion_status": "endless", "notes": "Still playing runs."},
    )

    assert "Rating (optional)" in page and "Completion status" in page
    assert response.status_code == 302
    saved.refresh_from_db()
    assert saved.rating == Decimal("4.5")
    assert saved.completion_status == SavedGame.CompletionStatus.ENDLESS
    assert saved.notes == "Still playing runs."
    assert messages_of(response) == ["Saved your changes to Hades."]

    # The saved values are shown back, and the rating can be cleared again.
    page = logged_in_client.get(detail_url(saved)).content.decode()
    assert '<option value="4.5" selected>' in page
    assert '<option value="endless" selected>' in page
    assert 'aria-label="Rated 4.5 out of 5"' in page
    logged_in_client.post(detail_url(saved), {"rating": "", "completion_status": "endless"})
    saved.refresh_from_db()
    assert saved.rating is None


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({"rating": "3.3", "completion_status": "completed"}, "rating"),
        ({"rating": "5.5", "completion_status": "completed"}, "rating"),
        ({"rating": "4.0", "completion_status": ""}, "completion_status"),
        ({"rating": "4.0", "completion_status": "finished"}, "completion_status"),
    ],
)
def test_obtained_details_form_rejects_bad_values_and_saves_nothing(logged_in_client, data, field):
    saved = obtained_game()

    response = logged_in_client.post(detail_url(saved), data)

    assert response.status_code == 200
    assert response.context["form"].errors.keys() == {field}
    saved.refresh_from_db()
    assert (saved.rating, saved.completion_status) == (None, "not_started")


# --- My games tabs -------------------------------------------------------------------------


def test_each_tab_lists_only_games_in_its_state(logged_in_client):
    saved_game_for(cheapshark_id="1", title="Hades")
    obtained = obtained_game(cheapshark_id="2", title="Celeste")
    SavedGame.objects.filter(pk=obtained.pk).update(
        rating=Decimal("3.5"), completion_status="completed", notes="Beat chapter 9"
    )
    url = reverse("games:my_games")

    wishlist_tab = unescape(logged_in_client.get(url).content.decode())
    obtained_tab = unescape(logged_in_client.get(url, {"tab": "obtained"}).content.decode())

    assert "Hades" in wishlist_tab and "Celeste" not in wishlist_tab
    assert "Wishlist (1)" in wishlist_tab and "Obtained (1)" in wishlist_tab
    assert "↻ Refresh prices" in wishlist_tab
    assert "Celeste" in obtained_tab and "Hades" not in obtained_tab
    assert "↻ Refresh prices" not in obtained_tab
    assert 'aria-label="Rated 3.5 out of 5"' in obtained_tab
    assert ">Completed</span>" in obtained_tab
    assert "Beat chapter 9" in obtained_tab
    assert "Obtained " + timezone.localtime(obtained.date_obtained).strftime("%b") in obtained_tab


def test_obtained_tab_lists_highest_rated_first_and_unrated_last(logged_in_client):
    for cheapshark_id, title, rating in [
        ("1", "Low", "2.0"),
        ("2", "None", None),
        ("3", "Top", "5.0"),
    ]:
        saved = obtained_game(cheapshark_id=cheapshark_id, title=title)
        SavedGame.objects.filter(pk=saved.pk).update(rating=rating)

    response = logged_in_client.get(reverse("games:my_games"), {"tab": "obtained"})

    assert [saved.game.title for saved in response.context["saved_games"]] == ["Top", "Low", "None"]


def test_an_unknown_tab_shows_the_wishlist_and_an_empty_obtained_tab_explains(logged_in_client):
    url = reverse("games:my_games")

    unknown = logged_in_client.get(url, {"tab": "nonsense"})
    empty = unescape(logged_in_client.get(url, {"tab": "obtained"}).content.decode())

    assert unknown.status_code == 200
    assert unknown.context["tab"] == "wishlist"
    assert "No obtained games yet." in empty


def test_removing_an_obtained_game_returns_to_the_obtained_tab(logged_in_client):
    saved = obtained_game()

    response = logged_in_client.post(reverse("games:saved_game_delete", args=[saved.pk]))

    assert response["Location"] == reverse("games:my_games") + "?tab=obtained"
    assert not SavedGame.objects.filter(pk=saved.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_the_migration_fixes_rows_that_break_the_state_rules_before_adding_the_constraint():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    before, after = (
        [("games", "0002_game_historical_low")],
        [("games", "0003_saved_game_obtained_state")],
    )
    executor = MigrationExecutor(connection)
    executor.migrate(before)
    old_apps = executor.loader.project_state(before).apps
    user = old_apps.get_model("auth", "User").objects.create(username="old")
    Game = old_apps.get_model("games", "Game")
    OldSaved = old_apps.get_model("games", "SavedGame")
    common = {
        "current_price": "1.00",
        "retail_price": "2.00",
        "current_store_id": "1",
        "current_deal_id": "d",
        "price_updated_at": timezone.now(),
    }
    no_priority = OldSaved.objects.create(
        user=user, game=Game.objects.create(cheapshark_id="1", title="A", **common), priority=None
    )
    obtained = OldSaved.objects.create(
        user=user,
        game=Game.objects.create(cheapshark_id="2", title="B", **common),
        state="obtained",
    )

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(after)

    no_priority = SavedGame.objects.get(pk=no_priority.pk)
    obtained = SavedGame.objects.get(pk=obtained.pk)
    assert no_priority.priority == SavedGame.Priority.MEDIUM
    assert (obtained.priority, obtained.completion_status) == (None, "not_started")
    assert obtained.date_obtained == obtained.date_added
