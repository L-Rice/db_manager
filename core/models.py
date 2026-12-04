"""
core.models - 数据模型

包含：部门 Department、集群 Cluster、数据库实例 DBInstance、
实例凭证 InstanceCredential（加密密码 + 轮换历史）、请求耗时日志 RequestLog、
每日实例统计 DailyInstanceStat。
"""
from django.db import models


class Department(models.Model):
    """部门"""

    name = models.CharField("部门名称", max_length=100, unique=True)
    code = models.CharField("部门编码", max_length=32, unique=True)
    parent = models.ForeignKey(
        "self", verbose_name="上级部门", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="children",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "部门"
        verbose_name_plural = verbose_name
        ordering = ["id"]

    def __str__(self):
        return self.name


class Cluster(models.Model):
    """集群：一组数据库实例的逻辑分组，隶属某个部门"""

    class Env(models.TextChoices):
        PROD = "prod", "生产"
        PRE = "pre", "预发"
        TEST = "test", "测试"

    name = models.CharField("集群名称", max_length=100, unique=True)
    env = models.CharField("环境", max_length=16, choices=Env.choices, default=Env.PROD)
    department = models.ForeignKey(
        Department, verbose_name="所属部门", on_delete=models.PROTECT,
        related_name="clusters",
    )
    region = models.CharField("地域/机房", max_length=64, blank=True, default="")
    description = models.TextField("描述", blank=True, default="")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "集群"
        verbose_name_plural = verbose_name
        ordering = ["id"]

    def __str__(self):
        return f"{self.name}({self.get_env_display()})"


class DBInstance(models.Model):
    """数据库实例"""

    class DbType(models.TextChoices):
        MYSQL = "mysql", "MySQL"
        POSTGRES = "postgres", "PostgreSQL"
        REDIS = "redis", "Redis"
        MONGO = "mongo", "MongoDB"
        SQLSERVER = "sqlserver", "SQL Server"

    class Status(models.TextChoices):
        ONLINE = "online", "在线"
        OFFLINE = "offline", "下线"
        MAINTENANCE = "maintenance", "维护中"

    name = models.CharField("实例名称", max_length=100, unique=True)
    db_type = models.CharField("数据库类型", max_length=16, choices=DbType.choices)
    host = models.CharField("主机地址", max_length=255)
    port = models.PositiveIntegerField("端口")
    cluster = models.ForeignKey(
        Cluster, verbose_name="所属集群", on_delete=models.PROTECT, related_name="instances"
    )
    status = models.CharField("状态", max_length=16, choices=Status.choices, default=Status.ONLINE)

    # 当前生效的账号与加密后的密码
    username = models.CharField("账号", max_length=64, blank=True, default="")
    encrypted_password = models.BinaryField("加密密码", null=True, blank=True, editable=False)

    last_rotated_at = models.DateTimeField("最近密码轮换时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "数据库实例"
        verbose_name_plural = verbose_name
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=("host", "port"), name="uniq_instance_endpoint"),
        ]

    def __str__(self):
        return f"{self.name}({self.host}:{self.port})"

    @property
    def department(self):
        """实例所属部门（经由集群获得）"""
        return self.cluster.department


class InstanceCredential(models.Model):
    """实例凭证：保留每次密码轮换后的加密记录，便于审计追溯"""

    instance = models.ForeignKey(
        DBInstance, verbose_name="实例", on_delete=models.CASCADE, related_name="credentials"
    )
    username = models.CharField("账号", max_length=64)
    encrypted_password = models.BinaryField("加密密码")
    rotated_at = models.DateTimeField("轮换时间", auto_now_add=True)

    class Meta:
        verbose_name = "实例凭证"
        verbose_name_plural = verbose_name
        ordering = ["-rotated_at"]


class RequestLog(models.Model):
    """请求耗时日志（由 RequestTimingMiddleware 写入）"""

    method = models.CharField("请求方法", max_length=10)
    path = models.CharField("请求路径", max_length=512)
    status_code = models.PositiveIntegerField("响应状态码")
    duration_ms = models.FloatField("耗时(毫秒)")
    created_at = models.DateTimeField("请求时间", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "请求日志"
        verbose_name_plural = verbose_name


class DailyInstanceStat(models.Model):
    """每日实例数量统计（按部门 / 部门+集群 维度）"""

    stat_date = models.DateField("统计日期", db_index=True)
    department = models.ForeignKey(
        Department, verbose_name="部门", on_delete=models.CASCADE, related_name="+"
    )
    # cluster 为空表示「仅按部门维度」的统计行
    cluster = models.ForeignKey(
        Cluster, verbose_name="集群", null=True, blank=True,
        on_delete=models.CASCADE, related_name="+",
    )
    instance_count = models.PositiveIntegerField("实例数量")
    created_at = models.DateTimeField("写入时间", auto_now_add=True)

    class Meta:
        verbose_name = "每日实例统计"
        verbose_name_plural = verbose_name
        constraints = [
            models.UniqueConstraint(
                fields=("stat_date", "department", "cluster"), name="uniq_daily_stat"
            ),
        ]

    def __str__(self):
        scope = self.cluster.name if self.cluster else "全部集群"
        return f"{self.stat_date} {self.department.name}/{scope}: {self.instance_count}"
