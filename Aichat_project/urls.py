from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('Aichat_app.urls')),  # Replace 'myapp' with your app name
]
