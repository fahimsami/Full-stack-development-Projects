from django.urls import path

from . import views

urlpatterns = [
    path("", views.dash_home, name="dash_home"),
    path("cars/", views.dash_cars, name="dash_cars"),
    path("cars/add/", views.dash_car_add, name="dash_car_add"),
    path("cars/<int:pk>/", views.dash_car_edit, name="dash_car_edit"),
    path("cars/<int:pk>/photos/<int:image_pk>/delete/", views.dash_car_image_delete, name="dash_car_image_delete"),
    path("bookings/", views.dash_bookings, name="dash_bookings"),
    path("bookings/<int:pk>/", views.dash_booking_detail, name="dash_booking_detail"),
    path("bookings/<int:pk>/<str:action>/", views.dash_booking_action, name="dash_booking_action"),
    path("blocks/", views.dash_blocks, name="dash_blocks"),
    path("blocks/<int:pk>/delete/", views.dash_block_delete, name="dash_block_delete"),
    path("settings/", views.dash_settings, name="dash_settings"),
]
