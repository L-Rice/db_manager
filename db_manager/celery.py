"""
Celery 应用配置。
- worker: celery -A db_manager worker -l info
- beat  : celery -A db_manager beat -l info   （负责两个定时任务）
"""
import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "db_manager.settings")

app = Celery("db_manager")
app.config_from_object("django.conf:settings", namespace="CELERY")

# ---------------------------------------------------------------------------
# 定时任务调度（beat）
# 笔试题 3：每 12 小时轮换所有实例密码（00:00 / 12:00 各触发一次）
# 笔试题 4：每天 00:00 按部门、集群维度统计实例数量并落库
# ---------------------------------------------------------------------------
app.conf.beat_schedule = {
    "rotate-instance-passwords-every-12-hours": {
        "task": "core.tasks.rotate_all_instance_passwords",
        "schedule": crontab(hour="*/12", minute=0),
    },
    "daily-instance-stats-at-midnight": {
        "task": "core.tasks.collect_daily_instance_stats",
        "schedule": crontab(hour=0, minute=0),
    },
}
app.conf.timezone = "Asia/Shanghai"

app.autodiscover_tasks()
