from django.contrib import admin

from .models import Game, PriceSnapshot, SavedGame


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
    list_display = ["game", "user", "state", "priority", "date_added"]
    list_filter = ["state", "priority"]
    list_select_related = ["game", "user"]
