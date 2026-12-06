from django.contrib import admin

from apps.notifications.models import Broadcast, Notification, NotificationPreference


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ("user", "blood_requests", "broadcasts", "trip_updates")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("type", "user", "priority", "is_read", "push_status", "created_at")
    list_filter = ("type", "priority", "is_read", "push_status")
    search_fields = ("title", "body", "user__phone")


@admin.register(Broadcast)
class BroadcastAdmin(admin.ModelAdmin):
    list_display = ("title", "audience", "district", "blood_group", "sent_count", "status")
    list_filter = ("audience", "status")
    search_fields = ("title", "body")
