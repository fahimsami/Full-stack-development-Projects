from django.urls import path

from . import views

urlpatterns = [
    path("<slug:slug>/", views.car_detail, name="car_detail"),
]
