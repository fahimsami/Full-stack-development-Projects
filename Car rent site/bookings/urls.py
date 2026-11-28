from django.urls import path

from . import views

urlpatterns = [
    path("quote/<slug:slug>/", views.booking_quote, name="booking_quote"),
    path("create/<slug:slug>/", views.booking_create, name="booking_create"),
    path("my/", views.my_bookings, name="my_bookings"),
    path("<int:pk>/", views.booking_detail, name="booking_detail"),
]
