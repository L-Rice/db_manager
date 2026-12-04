"""
core.tasks - Celery 异步/定时任务

笔试题 3：rotate_all_instance_passwords  —— 每 12 小时轮换所有实例密码并加密记录
笔试题 4：collect_daily_instance_stats   —— 每天 00:00 按部门/集群维度统计实例数量落库
"""
import logging
import secrets
import string

from celery import shared_task
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from core.models import DailyInstanceStat, DBInstance, InstanceCredential
from core.utils.crypto import encrypt_password

logger = logging.getLogger("core.tasks")

# 密码策略：大小写字母 + 数字 + 少量符号，长度 20，保证包含每类字符
PASSWORD_ALPHABETS = [
    string.ascii_lowercase,
    string.ascii_uppercase,
    string.digits,
    "!@#$%^&*-_=+",
]
PASSWORD_LENGTH = 20


def generate_random_password(length: int = PASSWORD_LENGTH) -> str:
    """密码学安全的随机密码，确保含小写、大写、数字、符号各至少 1 位"""
    pools = [secrets.choice(pool) for pool in PASSWORD_ALPHABETS]
    remaining = length - len(pools)
    all_chars = "".join(PASSWORD_ALPHABETS)
    pools += [secrets.choice(all_chars) for _ in range(remaining)]
    # 打乱顺序
    result = list(pools)
    for i in range(len(result) - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        result[i], result[j] = result[j], result[i]
    return "".join(result)


@shared_task(name="core.tasks.rotate_all_instance_passwords")
def rotate_all_instance_passwords():
    """
    轮换所有在线实例的密码：
    1. 生成随机强密码；
    2. Fernet 加密后写入实例当前密码，并新增一条 InstanceCredential 历史；
    3. 生产环境中此处还应调用真实数据库执行 ALTER USER（本笔试实现留 TODO 桩）。
    :return: 轮换统计
    """
    instances = DBInstance.objects.filter(status=DBInstance.Status.ONLINE)
    rotated, failed = 0, []
    for instance in instances.iterator():
        try:
            new_password = generate_random_password()
            encrypted = encrypt_password(new_password)
            with transaction.atomic():
                instance.encrypted_password = encrypted
                instance.last_rotated_at = timezone.now()
                instance.save(update_fields=["encrypted_password", "last_rotated_at"])
                InstanceCredential.objects.create(
                    instance=instance,
                    username=instance.username,
                    encrypted_password=encrypted,
                )
            # TODO: 生产环境在此调用真实数据库执行密码变更（ALTER USER ... IDENTIFIED BY ...）
            # apply_password_to_real_db(instance, new_password)
            rotated += 1
        except Exception as exc:  # 单个失败不影响其他实例
            failed.append({"instance": instance.name, "error": str(exc)})
            logger.exception("轮换实例 %s 密码失败", instance.name)

    summary = {"rotated": rotated, "failed": failed, "total": rotated + len(failed)}
    logger.info("密码轮换完成：%s", summary)
    return summary


@shared_task(name="core.tasks.collect_daily_instance_stats")
def collect_daily_instance_stats():
    """
    每天 00:00 统计实例数量并写入 DailyInstanceStat：
    - 按「部门」维度（cluster 为空）；
    - 按「部门 + 集群」维度。
    采用 update_or_create，任务重跑幂等。
    """
    today = timezone.localdate()

    rows = (
        DBInstance.objects.values("cluster__department_id", "cluster_id")
        .annotate(count=Count("id"))
        .order_by()
    )

    written = 0
    for row in rows:
        dep_id = row["cluster__department_id"]
        if dep_id is None:
            continue
        cluster_id = row["cluster_id"]

        # 部门 + 集群 维度
        DailyInstanceStat.objects.update_or_create(
            stat_date=today,
            department_id=dep_id,
            cluster_id=cluster_id,
            defaults={"instance_count": row["count"]},
        )
        written += 1

    # 仅部门 维度（cluster=None）：同一部门下各集群计数求和
    dept_counts = (
        DailyInstanceStat.objects.filter(stat_date=today, cluster__isnull=False)
        .values("department_id")
        .annotate(total=Sum("instance_count"))
    )
    for row in dept_counts:
        DailyInstanceStat.objects.update_or_create(
            stat_date=today,
            department_id=row["department_id"],
            cluster=None,
            defaults={"instance_count": row["total"]},
        )
        written += 1

    summary = {"date": str(today), "rows_written": written}
    logger.info("每日统计完成：%s", summary)
    return summary
