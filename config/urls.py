from django.urls import include, path

from core.admin import technical_admin_site

urlpatterns = [
    path("django-admin/", technical_admin_site.urls),
    path("", include("core.urls")),
]
