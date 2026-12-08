import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse


@pytest.mark.django_db
def test_signup_creates_account_and_lands_on_my_games_logged_in(client):
    response = client.post(
        reverse("accounts:signup"),
        {
            "username": "newplayer",
            "password1": "a-Strong-pass-123",
            "password2": "a-Strong-pass-123",
        },
    )

    assert response.status_code == 302
    assert response.url == reverse("games:my_games")
    assert get_user_model().objects.filter(username="newplayer").exists()

    landing = client.get(response.url)
    assert landing.status_code == 200
    assert landing.wsgi_request.user.is_authenticated
    assert landing.wsgi_request.user.username == "newplayer"


def test_signed_in_user_is_sent_to_my_games_instead_of_signing_up_again(logged_in_client):
    assert logged_in_client.get(reverse("accounts:signup")).url == reverse("games:my_games")

    response = logged_in_client.post(
        reverse("accounts:signup"),
        {
            "username": "second-account",
            "password1": "a-Strong-pass-123",
            "password2": "a-Strong-pass-123",
        },
    )

    assert response.url == reverse("games:my_games")
    assert not get_user_model().objects.filter(username="second-account").exists()
    assert logged_in_client.get(response.url).wsgi_request.user.username == "player"
