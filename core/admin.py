"""
core.admin - Django Admin 注册
"""
from django.contrib import admin

from core.models import (
    DailyInstanceStat,
    DBInstance,
    InstanceCredential,
    RequestLog,
    Cluster,
    Department,
)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "code", "parent", "created_at"]
    search_fields = ["name", "code"]


@admin.register(Cluster)
class ClusterAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "env", "department", "region", "created_at"]
    list_filter = ["env", "department"]
    search_fields = ["name"]


@admin.register(DBInstance)
class DBInstanceAdmin(admin.ModelAdmin):
    list_display = ["id", "name", "db_type", "host", "port", "cluster",
                    "status", "username", "last_rotated_at"]
    list_filter = ["db_type", "status", "cluster"]
    search_fields = ["name", "host"]
    readonly_fields = ["last_rotated_at", "created_at", "updated_at"]


@admin.register(InstanceCredential)
class InstanceCredentialAdmin(admin.ModelAdmin):
    """凭证审计：只展示轮换时间，不展示密码内容"""
    list_display = ["id", "instance", "username", "rotated_at"]
    list_filter = ["instance"]
    readonly_fields = ["instance", "username", "encrypted_password", "rotated_at"]

    def has_add_permission(self, request):
        return False


@admin.register(RequestLog)
class RequestLogAdmin(admin.ModelAdmin):
    list_display = ["id", "method", "path", "status_code", "duration_ms", "created_at"]
    list_filter = ["method", "status_code"]


@admin.register(DailyInstanceStat)
class DailyStatAdmin(admin.ModelAdmin):
    list_display = ["id", "stat_date", "department", "cluster", "instance_count"]
    list_filter = ["stat_date", "department"]
