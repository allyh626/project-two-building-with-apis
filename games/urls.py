from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "games"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="games:my_games"), name="home"),
    path("my-games/", views.my_games, name="my_games"),
    path("browse/", views.browse, name="browse"),
]
