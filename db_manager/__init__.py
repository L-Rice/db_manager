# 使 Celery 应用随包加载
from .celery import app as celery_app  # noqa: F401

__all__ = ("celery_app",)
