from django.urls import path

from . import views

urlpatterns = [
    path("start/<int:booking_id>/", views.payment_start, name="payment_start"),
    path("success/", views.payment_success, name="payment_success"),
    path("fail/", views.payment_fail, name="payment_fail"),
    path("cancel/", views.payment_cancel, name="payment_cancel"),
    path("ipn/", views.payment_ipn, name="payment_ipn"),
    path("result/<str:tran_id>/", views.payment_result, name="payment_result"),
]
