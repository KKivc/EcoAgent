"""RuntimeSettings — 运行时配置覆盖层。

支持在进程内覆盖配置项，覆盖层优先级高于环境变量。
重启后覆盖丢失（仅内存存储）。

用法::

    from ecoagent.infra.settings import RuntimeSettings

    s = RuntimeSettings()
    s.set("llm_temperature", "0.5")
    val = s.get("llm_temperature")  # "0.5"（来自覆盖层）
    val = s.get("llm_model")        # 来自环境变量或 None
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


class RuntimeSettings:
    """运行时配置覆盖层。

    ``get(key)`` 优先返回覆盖层的值，其次环境变量，最后默认值。
    ``set(key, value)`` 只允许写入白名单字段，且会校验值范围。
    """

    ALLOWLIST: frozenset[str] = frozenset({
        "llm_model",
        "llm_temperature",
        "top_k",
        "retrieval_mode",
    })

    SENSITIVE_PATTERNS: list[str] = [
        "KEY",
        "PASSWORD",
        "SECRET",
        "TOKEN",
        "URI",
    ]

    # 值校验器：key → callable(value_str) → bool
    _VALUE_VALIDATORS: dict[str, callable] = {
        "llm_temperature": lambda v: 0.0 <= _try_float(v) <= 1.0,
        "top_k": lambda v: 1 <= _try_int(v) <= 20,
        "retrieval_mode": lambda v: v in ("hybrid", "vector"),
    }

    def __init__(self) -> None:
        self._overrides: dict[str, str] = {}

    def get(self, key: str, default: str | None = None) -> str | None:
        """获取配置值。

        优先级：覆盖层 > 环境变量 > 默认值。

        Args:
            key: 配置键名（区分大小写）。
            default: 均不存在时返回的默认值。

        Returns:
            配置值字符串，或 ``default``。
        """
        if key in self._overrides:
            return self._overrides[key]
        val = os.getenv(key) or os.getenv(key.upper())
        return val if val is not None else default

    def set(self, key: str, value: str) -> None:
        """设置运行时配置覆盖。

        Args:
            key: 配置键名（必须在 :attr:`ALLOWLIST` 中）。
            value: 配置值。

        Raises:
            ValueError: key 不在白名单、是敏感字段、或值不合法。
        """
        self._validate_key(key)
        self._validate_value(key, value)
        self._overrides[key] = value

    def get_all(self) -> dict[str, str | None]:
        """返回所有可配置的非敏感项。

        Returns:
            ``{key: value, ...}`` 按字母序。值可能为 ``None``（对应环境变量未设置时）。
        """
        result: dict[str, str | None] = {}
        for key in sorted(self.ALLOWLIST):
            if self._is_sensitive(key):
                continue
            result[key] = self.get(key)
        return result

    # ── 内部校验 ──────────────────────────────────────────

    def _validate_key(self, key: str) -> None:
        """校验 key：拒绝敏感字段和非白名单字段。"""
        if self._is_sensitive(key):
            raise ValueError(f"Cannot modify sensitive config key: {key}")
        if key not in self.ALLOWLIST:
            raise ValueError(f"Config key '{key}' is not in allowlist")

    def _validate_value(self, key: str, value: str) -> None:
        """校验 value：如果该字段有校验器则执行。"""
        validator = self._VALUE_VALIDATORS.get(key)
        if validator is not None and not validator(value):
            raise ValueError(f"Invalid value for '{key}': {value!r}")

    def _is_sensitive(self, key: str) -> bool:
        """判断 key 是否属于敏感字段。"""
        upper = key.upper()
        return any(p in upper for p in self.SENSITIVE_PATTERNS)


# ── 辅助函数 ─────────────────────────────────────────────────


def _try_float(v: str) -> float:
    """安全转换为 float，失败返回 NaN。"""
    try:
        return float(v)
    except (ValueError, TypeError):
        return float("nan")


def _try_int(v: str) -> int:
    """安全转换为 int，失败返回 0。"""
    try:
        return int(v)
    except (ValueError, TypeError):
        return 0
