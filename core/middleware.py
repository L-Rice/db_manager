"""
core.middleware - 请求耗时统计中间件（笔试题 5）

对每个请求：
1. 计算请求处理耗时（毫秒）；
2. 写入响应头 X-Request-Duration-Ms，便于调用方观察；
3. 记录 INFO 日志，并落库 RequestLog（异常请求也会记录）。
"""
import logging
import time

logger = logging.getLogger("core.middleware")


class RequestTimingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        try:
            response = self.get_response(request)
        except Exception:
            # 即使视图抛异常也要统计耗时（DEBUG 下 Django 会继续向上抛）
            duration_ms = (time.perf_counter() - start) * 1000
            self._log(request, 500, duration_ms)
            raise

        duration_ms = (time.perf_counter() - start) * 1000
        response["X-Request-Duration-Ms"] = f"{duration_ms:.2f}"
        self._log(request, response.status_code, duration_ms)
        return response

    def _log(self, request, status_code: int, duration_ms: float):
        # 过滤静态资源，减少噪音
        path = request.get_full_path() or request.path
        if path.startswith("/static/") or path.startswith("/media/"):
            return

        logger.info(
            '%s "%s %s" %s %.2fms',
            request.META.get("REMOTE_ADDR", "-"),
            request.method,
            path,
            status_code,
            duration_ms,
        )

        try:
            from core.models import RequestLog

            RequestLog.objects.create(
                method=request.method,
                path=path[:512],
                status_code=status_code,
                duration_ms=round(duration_ms, 2),
            )
        except Exception:
            # 统计本身不应影响业务请求
            logger.exception("写入 RequestLog 失败")
