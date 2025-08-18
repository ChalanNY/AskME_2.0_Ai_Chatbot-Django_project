from django.urls import path
from . import views

urlpatterns = [
    path('', views.askme_chat, name='askme_chat'),  # Main page with form & response
]
