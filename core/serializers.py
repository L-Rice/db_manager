"""
core.serializers
"""
import secrets
import string

from rest_framework import serializers

from core.models import Cluster, DailyInstanceStat, DBInstance, Department, InstanceCredential
from core.utils.crypto import encrypt_password


class DepartmentSerializer(serializers.ModelSerializer):
    instance_count = serializers.IntegerField(read_only=True, default=0)
    cluster_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Department
        fields = ["id", "name", "code", "parent", "created_at",
                  "instance_count", "cluster_count"]
        read_only_fields = ["created_at"]


class ClusterSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    instance_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Cluster
        fields = ["id", "name", "env", "department", "department_name", "region",
                  "description", "instance_count", "created_at"]
        read_only_fields = ["created_at"]


class InstanceCredentialSerializer(serializers.ModelSerializer):
    class Meta:
        model = InstanceCredential
        fields = ["id", "username", "rotated_at"]  # 不返回任何密码内容


class DBInstanceSerializer(serializers.ModelSerializer):
    """实例序列化器：创建时可指定初始密码，未指定则自动生成（并加密入库）"""

    department_name = serializers.SerializerMethodField()
    cluster_name = serializers.CharField(source="cluster.name", read_only=True)
    last_rotated_at = serializers.DateTimeField(read_only=True)
    initial_password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, default="",
        help_text="初始密码，留空则自动生成强随机密码",
    )

    class Meta:
        model = DBInstance
        fields = [
            "id", "name", "db_type", "host", "port", "cluster", "cluster_name",
            "department_name", "status", "username", "initial_password",
            "last_rotated_at", "created_at", "updated_at",
        ]
        read_only_fields = ["last_rotated_at", "created_at", "updated_at"]

    def get_department_name(self, obj) -> str:
        return obj.department.name if obj.department else ""

    def validate_port(self, value):
        if not 1 <= value <= 65535:
            raise serializers.ValidationError("端口必须在 1~65535 之间")
        return value

    def create(self, validated_data):
        password = validated_data.pop("initial_password") or _random_password()
        username = validated_data.get("username", "")
        instance = DBInstance(**validated_data)
        instance.encrypted_password = encrypt_password(password)
        instance.save()
        InstanceCredential.objects.create(
            instance=instance, username=username,
            encrypted_password=instance.encrypted_password,
        )
        return instance

    def update(self, instance, validated_data):
        validated_data.pop("initial_password", None)  # 更新不允许借道改密码，走轮换任务
        return super().update(instance, validated_data)


def _random_password(length: int = 20) -> str:
    pools = [
        string.ascii_lowercase, string.ascii_uppercase,
        string.digits, "!@#$%^&*-_=+",
    ]
    chars = [secrets.choice(p) for p in pools]
    all_chars = "".join(pools)
    chars += [secrets.choice(all_chars) for _ in range(length - len(chars))]
    return "".join(chars)


class DailyStatSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    cluster_name = serializers.SerializerMethodField()

    class Meta:
        model = DailyInstanceStat
        fields = ["id", "stat_date", "department", "department_name",
                  "cluster", "cluster_name", "instance_count"]

    def get_cluster_name(self, obj) -> str:
        return obj.cluster.name if obj.cluster else "（全部集群）"
