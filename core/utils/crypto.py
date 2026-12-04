"""
core.utils.crypto - 实例密码加密/解密工具

使用 cryptography 的 Fernet（AES-128-CBC + HMAC-SHA256）做对称加密，
密钥来自 settings.FERNET_KEY。
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _get_fernet() -> Fernet:
    raw = settings.FERNET_KEY.encode()
    # 允许直接配置原始 Fernet key；否则用 SHA-256 派生
    try:
        return Fernet(raw)
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
        return Fernet(derived)


def encrypt_password(plain: str) -> bytes:
    """明文 -> 加密字节串"""
    return _get_fernet().encrypt(plain.encode("utf-8"))


def decrypt_password(encrypted: bytes) -> str:
    """加密字节串 -> 明文；密钥不匹配/数据损坏时抛 InvalidToken"""
    if encrypted is None:
        return ""
    try:
        return _get_fernet().decrypt(bytes(encrypted)).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("密码解密失败：密钥不匹配或数据损坏") from exc
