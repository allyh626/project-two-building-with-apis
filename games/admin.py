from django.contrib import admin

from .models import Collection, Game, PriceSnapshot, SavedGame


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    list_display = ["title", "cheapshark_id", "current_price", "retail_price", "price_updated_at"]
    search_fields = ["title", "cheapshark_id", "steam_app_id"]


@admin.register(PriceSnapshot)
class PriceSnapshotAdmin(admin.ModelAdmin):
    list_display = ["game", "price", "retail_price", "store_id", "fetched_at"]
    list_select_related = ["game"]


@admin.register(SavedGame)
class SavedGameAdmin(admin.ModelAdmin):
    list_display = [
        "game",
        "user",
        "state",
        "priority",
        "rating",
        "completion_status",
        "date_added",
    ]
    list_filter = ["state", "priority", "completion_status"]
    list_select_related = ["game", "user"]


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ["name", "user"]
    list_select_related = ["user"]
    search_fields = ["name"]
    filter_horizontal = ["saved_games"]
