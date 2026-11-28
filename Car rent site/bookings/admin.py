from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("code", "car", "customer", "start", "end", "status", "total", "advance")
    list_filter = ("status",)
