from django.urls import path
from rest_framework.routers import DefaultRouter

from . import api

router = DefaultRouter()
router.register("saved-games", api.SavedGameViewSet, basename="saved-game")
router.register("collections", api.CollectionViewSet, basename="collection")

app_name = "api"

urlpatterns = [
    path("search/", api.GameSearchView.as_view(), name="search"),
    *router.urls,
]
