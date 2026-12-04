"""
core.urls - API 路由
"""
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from core.views import (
    ClusterViewSet,
    DailyStatView,
    DBInstanceViewSet,
    DepartmentViewSet,
)

router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("clusters", ClusterViewSet, basename="cluster")
router.register("instances", DBInstanceViewSet, basename="instance")

urlpatterns = [
    path("", include(router.urls)),
    path("stats/daily/", DailyStatView.as_view(), name="daily-stats"),
]
