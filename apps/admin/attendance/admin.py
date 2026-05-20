"""Django admin views for SAS data.

Tables managed by Alembic (in apps/backend) — Django reads only.
"""

from __future__ import annotations

from django.contrib import admin
from django.db import models


class UserModel(models.Model):
    """Read-only mirror of users table."""

    id = models.IntegerField(primary_key=True)
    full_name = models.CharField(max_length=255)
    role = models.CharField(max_length=32)
    photo_url = models.TextField(null=True, blank=True)
    email = models.CharField(max_length=255, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    synced_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "users"

    def __str__(self) -> str:  # noqa: D401
        return f"{self.full_name} ({self.role})"


class CameraModel(models.Model):
    """Read-only mirror of cameras."""

    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=128)
    location = models.CharField(max_length=255)
    rtsp_url = models.TextField()
    status = models.CharField(max_length=32)

    class Meta:
        managed = False
        db_table = "cameras"


@admin.register(UserModel)
class UserAdmin(admin.ModelAdmin):
    list_display = ("id", "full_name", "role", "is_active", "synced_at")
    list_filter = ("role", "is_active")
    search_fields = ("full_name", "email")
    readonly_fields = tuple(f.name for f in UserModel._meta.fields)


@admin.register(CameraModel)
class CameraAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "location", "status")
    list_filter = ("status",)
