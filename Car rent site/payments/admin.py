from django.contrib import admin

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("tran_id", "booking", "amount", "status", "created_at", "paid_at")
    list_filter = ("status",)
    search_fields = ("tran_id", "val_id")
    readonly_fields = ("booking", "tran_id", "amount", "val_id", "raw", "created_at", "paid_at")
