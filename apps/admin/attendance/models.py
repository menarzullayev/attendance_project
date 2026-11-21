"""Unmanaged Django models — read SQLAlchemy-owned tables.

Migrations are handled by Alembic in apps/backend (single source of truth).
"""

from __future__ import annotations

from django.db import models


class Faculty(models.Model):
    id = models.IntegerField(primary_key=True)
    name_uz = models.CharField(max_length=255)
    name_ru = models.CharField(max_length=255, null=True, blank=True)
    name_en = models.CharField(max_length=255, null=True, blank=True)
    code = models.CharField(max_length=32, null=True, blank=True)
    synced_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "faculties"
        verbose_name = "Faculty"
        verbose_name_plural = "Faculties"

    def __str__(self) -> str:  # noqa: D401
        return self.name_uz


class Department(models.Model):
    id = models.IntegerField(primary_key=True)
    faculty = models.ForeignKey(
        Faculty, on_delete=models.DO_NOTHING, db_column="faculty_id"
    )
    name_uz = models.CharField(max_length=255)
    code = models.CharField(max_length=32, null=True, blank=True)
    synced_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "departments"

    def __str__(self) -> str:
        return f"{self.name_uz} ({self.faculty.name_uz if self.faculty else '—'})"


class Group(models.Model):
    id = models.IntegerField(primary_key=True)
    department = models.ForeignKey(
        Department, on_delete=models.DO_NOTHING, db_column="department_id"
    )
    name = models.CharField(max_length=64)
    year = models.IntegerField(null=True, blank=True)
    academic_year = models.CharField(max_length=16, null=True, blank=True)
    synced_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "groups_"

    def __str__(self) -> str:
        return self.name


class User(models.Model):
    id = models.IntegerField(primary_key=True)
    full_name = models.CharField(max_length=255)
    role = models.CharField(max_length=32)
    group = models.ForeignKey(
        Group, on_delete=models.SET_NULL, null=True, blank=True, db_column="group_id"
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="department_id",
        related_name="users_dept",
    )
    faculty = models.ForeignKey(
        Faculty,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="faculty_id",
        related_name="users_fac",
    )
    photo_url = models.TextField(null=True, blank=True)
    email = models.CharField(max_length=255, null=True, blank=True)
    phone = models.CharField(max_length=32, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    synced_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "users"
        ordering = ["full_name"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.role})"


class Camera(models.Model):
    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=128)
    location = models.CharField(max_length=255)
    rtsp_url = models.TextField()
    status = models.CharField(max_length=32, default="active")
    last_seen = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "cameras"

    def __str__(self) -> str:
        return f"{self.name} ({self.location})"


class RecognitionEvent(models.Model):
    id = models.UUIDField(primary_key=True)
    user_id = models.IntegerField()
    full_name = models.CharField(max_length=255)
    role = models.CharField(max_length=32)
    seen_at = models.DateTimeField()
    camera_id = models.IntegerField()
    confidence = models.FloatField()
    snapshot_url = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=16, default="pending")
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "recognition_events"
        ordering = ["-seen_at"]


class AuthUser(models.Model):
    id = models.AutoField(primary_key=True)
    email = models.CharField(max_length=255, unique=True)
    password_hash = models.CharField(max_length=255)
    role = models.CharField(max_length=32, default="admin")
    is_active = models.BooleanField(default=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "auth_users"

    def __str__(self) -> str:
        return self.email


class AuditLog(models.Model):
    id = models.BigAutoField(primary_key=True)
    actor_id = models.IntegerField(null=True, blank=True)
    actor_email = models.CharField(max_length=255, null=True, blank=True)
    action = models.CharField(max_length=64)
    resource = models.CharField(max_length=128, null=True, blank=True)
    ip_address = models.CharField(max_length=64, null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    payload = models.TextField(null=True, blank=True)
    timestamp = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "audit_log"
        ordering = ["-timestamp"]


class SyncOutbox(models.Model):
    id = models.UUIDField(primary_key=True)
    event_id = models.UUIDField()
    payload = models.TextField()
    status = models.CharField(max_length=16, default="pending")
    retry_count = models.IntegerField(default=0)
    last_error = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField()
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "sync_outbox"
        ordering = ["-created_at"]
