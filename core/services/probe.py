"""
core.services.probe - TCP 端口可达性探测
"""
import socket
import time


def probe_tcp(host: str, port: int, timeout: float = 3.0) -> dict:
    """
    探测 host:port 是否 TCP 可达。

    :return: {
        "reachable": bool,
        "host": str, "port": int,
        "latency_ms": float | None,   # 可达时给出建连耗时
        "error": str | None,          # 不可达时的原因
    }
    """
    start = time.perf_counter()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "reachable": True,
                "host": host,
                "port": int(port),
                "latency_ms": latency_ms,
                "error": None,
            }
    except OSError as exc:
        return {
            "reachable": False,
            "host": host,
            "port": int(port),
            "latency_ms": None,
            "error": f"{type(exc).__name__}: {exc}",
        }
