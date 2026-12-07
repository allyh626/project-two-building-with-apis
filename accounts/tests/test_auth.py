import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

PASSWORD = "a-Strong-pass-123"


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="player", password=PASSWORD)


def test_login_with_valid_credentials_lands_on_my_games(client, user):
    response = client.post(reverse("login"), {"username": "player", "password": PASSWORD})

    assert response.status_code == 302
    assert response.url == reverse("games:my_games")
    assert client.get(response.url).wsgi_request.user == user


def test_login_returns_to_the_page_that_required_it(client, user):
    response = client.post(
        f"{reverse('login')}?next=/browse/",
        {"username": "player", "password": PASSWORD, "next": "/browse/"},
    )

    assert response.url == "/browse/"


def test_login_with_wrong_password_shows_plain_message(client, user):
    response = client.post(reverse("login"), {"username": "player", "password": "wrong"})

    assert response.status_code == 200
    assert "don't match" in response.content.decode()
    assert not response.wsgi_request.user.is_authenticated


def test_logout_is_a_post_that_ends_the_session(client, user):
    client.force_login(user)

    response = client.post(reverse("logout"))

    assert response.status_code == 302
    assert response.url == reverse("login")
    follow_up = client.get(reverse("games:my_games"))
    assert follow_up.status_code == 302
    assert follow_up.url.startswith(reverse("login"))


def test_logout_by_get_is_refused(client, user):
    client.force_login(user)

    response = client.get(reverse("logout"))

    assert response.status_code == 405
    assert client.get(reverse("games:my_games")).status_code == 200


def test_signup_with_mismatched_passwords_shows_error_and_creates_nothing(client, db):
    response = client.post(
        reverse("accounts:signup"),
        {"username": "newplayer", "password1": PASSWORD, "password2": "different-Pass-456"},
    )

    assert response.status_code == 200
    assert response.context["form"].errors["password2"]
    assert not get_user_model().objects.filter(username="newplayer").exists()


def test_signup_with_taken_username_shows_error(client, user):
    response = client.post(
        reverse("accounts:signup"),
        {"username": "player", "password1": PASSWORD, "password2": PASSWORD},
    )

    assert response.status_code == 200
    assert response.context["form"].errors["username"]
    assert get_user_model().objects.filter(username="player").count() == 1
