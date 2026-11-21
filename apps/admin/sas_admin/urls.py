"""Django URL configuration."""

from __future__ import annotations

from django.contrib import admin
from django.http import HttpResponse
from django.urls import path


def health(_request) -> HttpResponse:  # noqa: ANN001
    return HttpResponse("ok")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", health),
]
