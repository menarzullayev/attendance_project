"""Django admin registrations for SAS data (read-mostly).

Tables managed by Alembic (in apps/backend) — Django reads only.
"""

from __future__ import annotations

from django.contrib import admin

from .models import (
    AuditLog,
    AuthUser,
    Camera,
    Department,
    Faculty,
    Group,
    RecognitionEvent,
    SyncOutbox,
    User,
)


@admin.register(Faculty)
class FacultyAdmin(admin.ModelAdmin):
    list_display = ("id", "name_uz", "code", "synced_at")
    search_fields = ("name_uz", "name_ru", "code")
    readonly_fields = ("id", "synced_at")


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("id", "name_uz", "faculty", "code", "synced_at")
    list_filter = ("faculty",)
    search_fields = ("name_uz", "code")
    readonly_fields = ("id", "synced_at")


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "department", "year", "academic_year")
    list_filter = ("department", "year")
    search_fields = ("name",)
    readonly_fields = ("id", "synced_at")


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "full_name",
        "role",
        "faculty",
        "department",
        "group",
        "is_active",
    )
    list_filter = ("role", "is_active", "faculty")
    search_fields = ("full_name", "email", "phone")
    readonly_fields = tuple(f.name for f in User._meta.fields)
    list_per_page = 50


@admin.register(Camera)
class CameraAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "location", "status", "last_seen")
    list_filter = ("status",)
    search_fields = ("name", "location")


@admin.register(RecognitionEvent)
class RecognitionEventAdmin(admin.ModelAdmin):
    list_display = (
        "seen_at",
        "full_name",
        "role",
        "camera_id",
        "confidence",
        "status",
    )
    list_filter = ("role", "status", "camera_id")
    search_fields = ("full_name", "user_id")
    date_hierarchy = "seen_at"
    list_per_page = 100
    readonly_fields = tuple(f.name for f in RecognitionEvent._meta.fields)


@admin.register(AuthUser)
class AuthUserAdmin(admin.ModelAdmin):
    list_display = ("id", "email", "role", "is_active", "last_login_at")
    list_filter = ("role", "is_active")
    search_fields = ("email",)
    readonly_fields = ("id", "password_hash", "created_at", "updated_at")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "timestamp",
        "actor_email",
        "action",
        "resource",
        "ip_address",
    )
    list_filter = ("action",)
    search_fields = ("actor_email", "action", "resource", "ip_address")
    date_hierarchy = "timestamp"
    readonly_fields = tuple(f.name for f in AuditLog._meta.fields)


@admin.register(SyncOutbox)
class SyncOutboxAdmin(admin.ModelAdmin):
    list_display = ("created_at", "event_id", "status", "retry_count", "sent_at")
    list_filter = ("status",)
    search_fields = ("event_id",)
    date_hierarchy = "created_at"
    readonly_fields = tuple(f.name for f in SyncOutbox._meta.fields)


admin.site.site_header = "Sammu Attendance System"
admin.site.site_title = "SAS Admin"
admin.site.index_title = "Boshqaruv paneli"
