from django.urls import path
from . import views

urlpatterns = [
    path('', views.askme_chat, name='askme_chat'),
    path("clear_chat/", views.clear_chat, name="clear_chat"),
    ]
