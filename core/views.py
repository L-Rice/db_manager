"""
core.views - REST API（笔试题 1、2）

- /api/departments/         部门 CRUD
- /api/clusters/            集群 CRUD
- /api/instances/           实例 CRUD
- /api/instances/{id}/probe/  TCP 端口可达性探测
- /api/instances/{id}/decrypt-password/  查看当前密码（管理员场景演示）
- /api/stats/daily/         每日统计数据查询
"""
import logging

from django.db.models import Count, Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import DailyInstanceStat, DBInstance, Cluster, Department
from core.serializers import (
    ClusterSerializer,
    DailyStatSerializer,
    DBInstanceSerializer,
    DepartmentSerializer,
)
from core.services.probe import probe_tcp
from core.utils.crypto import decrypt_password
from django.conf import settings

logger = logging.getLogger("core.views")


class DepartmentViewSet(viewsets.ModelViewSet):
    """部门增删改查"""

    queryset = Department.objects.annotate(
        cluster_count=Count("clusters", distinct=True),
        instance_count=Count("clusters__instances", distinct=True),
    ).order_by("id")
    serializer_class = DepartmentSerializer


class ClusterViewSet(viewsets.ModelViewSet):
    """集群增删改查"""

    queryset = (
        Cluster.objects.select_related("department")
        .annotate(instance_count=Count("instances"))
        .order_by("id")
    )
    serializer_class = ClusterSerializer


class DBInstanceViewSet(viewsets.ModelViewSet):
    """实例增删改查 + TCP 探测"""

    queryset = DBInstance.objects.select_related("cluster__department").all()
    serializer_class = DBInstanceSerializer

    # 支持简单过滤：?db_type=mysql&cluster=1&status=online&search=pay
    def get_queryset(self):
        qs = super().get_queryset()
        params = self.request.query_params
        if db_type := params.get("db_type"):
            qs = qs.filter(db_type=db_type)
        if cluster := params.get("cluster"):
            qs = qs.filter(cluster_id=cluster)
        if st := params.get("status"):
            qs = qs.filter(status=st)
        if keyword := params.get("search"):
            qs = qs.filter(
                Q(name__icontains=keyword)
                | Q(host__icontains=keyword)
                | Q(username__icontains=keyword)
            )
        return qs

    @action(detail=True, methods=["get", "post"], url_path="probe")
    def probe(self, request, pk=None):
        """探测实例 TCP 端口是否可达"""
        instance = self.get_object()
        timeout = float(request.query_params.get("timeout", settings.TCP_PROBE_TIMEOUT))
        result = probe_tcp(instance.host, instance.port, timeout=max(timeout, 0.1))
        http_status = status.HTTP_200_OK if result["reachable"] else status.HTTP_502_BAD_GATEWAY
        return Response(result, status=http_status)

    @action(detail=True, methods=["get"], url_path="decrypt-password")
    def decrypt_password(self, request, pk=None):
        """
        解密查看实例当前密码（演示加密可逆；生产环境应加管理员鉴权 + 审计）。
        """
        instance = self.get_object()
        try:
            password = decrypt_password(instance.encrypted_password)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": instance.id, "username": instance.username,
                         "password": password, "last_rotated_at": instance.last_rotated_at})

    @action(detail=True, methods=["post"], url_path="rotate-password")
    def rotate_password(self, request, pk=None):
        """手动触发单个实例的密码轮换（复用轮换逻辑）"""
        from core.tasks import rotate_all_instance_passwords

        instance = self.get_object()
        rotate_all_instance_passwords()  # 演示环境直接调用；生产可用 .delay().get()
        instance.refresh_from_db()
        return Response({"id": instance.id, "last_rotated_at": instance.last_rotated_at})


class DailyStatView(APIView):
    """每日实例统计数据查询：GET /api/stats/daily/?date=2025-01-01&department=1"""

    def get(self, request):
        date_str = request.query_params.get("date")
        qs = DailyInstanceStat.objects.select_related("department", "cluster")
        if date_str:
            qs = qs.filter(stat_date=date_str)
        dep_id = request.query_params.get("department")
        if dep_id:
            qs = qs.filter(department_id=dep_id)
        if request.query_params.get("dimension") == "cluster":
            qs = qs.filter(cluster__isnull=False)
        serializer = DailyStatSerializer(qs.order_by("department_id", "cluster_id"), many=True)
        return Response(serializer.data)
