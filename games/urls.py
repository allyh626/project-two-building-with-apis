from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "games"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="games:my_games"), name="home"),
    path("my-games/", views.my_games, name="my_games"),
    path("my-games/refresh/", views.refresh_wishlist, name="refresh_wishlist"),
    path("my-games/<int:pk>/", views.saved_game_detail, name="saved_game_detail"),
    path("my-games/<int:pk>/refresh/", views.refresh_saved_game, name="refresh_saved_game"),
    path("my-games/<int:pk>/obtain/", views.obtain_saved_game, name="obtain_saved_game"),
    path("my-games/<int:pk>/unobtain/", views.unobtain_saved_game, name="unobtain_saved_game"),
    path("my-games/<int:pk>/delete/", views.saved_game_delete, name="saved_game_delete"),
    path("collections/new/", views.collection_create, name="collection_create"),
    path("collections/<int:pk>/edit/", views.collection_edit, name="collection_edit"),
    path("collections/<int:pk>/delete/", views.collection_delete, name="collection_delete"),
    path("browse/", views.browse, name="browse"),
    path("browse/save/", views.save_game, name="save_game"),
]
