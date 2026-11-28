from django.urls import path

from . import views

urlpatterns = [
    path("<slug:slug>/busy/", views.car_busy_json, name="car_busy_json"),
    path("<slug:slug>/", views.car_detail, name="car_detail"),
]
