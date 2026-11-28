from django.contrib import admin

from .models import BlockedPeriod, Car, CarImage


class CarImageInline(admin.TabularInline):
    model = CarImage
    extra = 1


@admin.register(Car)
class CarAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "model_year", "hourly_rate", "daily_rate", "is_active")
    list_filter = ("is_active", "brand")
    search_fields = ("name", "brand")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [CarImageInline]


@admin.register(BlockedPeriod)
class BlockedPeriodAdmin(admin.ModelAdmin):
    list_display = ("car", "start", "end", "reason")
    list_filter = ("car",)
