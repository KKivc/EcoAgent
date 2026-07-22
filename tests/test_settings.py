"""Tests for RuntimeSettings — 运行时配置覆盖层。

测试策略：直接构造 RuntimeSettings，用 monkeypatch 模拟环境变量。
"""
from __future__ import annotations

import pytest

from ecoagent.infra.settings import RuntimeSettings


class TestGet:
    """RuntimeSettings.get()"""

    def test_returns_default_when_not_set(self):
        """无覆盖层、无环境变量 → 返回 default。"""
        s = RuntimeSettings()
        assert s.get("nonexistent_key", "fallback") == "fallback"

    def test_returns_override_over_env(self, monkeypatch):
        """覆盖层优先于环境变量。"""
        monkeypatch.setenv("llm_model", "env-value")
        s = RuntimeSettings()
        assert s.get("llm_model") == "env-value"

        s.set("llm_model", "override-value")
        assert s.get("llm_model") == "override-value"

    def test_returns_none_when_not_set_and_no_default(self):
        """无覆盖层、无环境变量、无默认值 → 返回 None。"""
        s = RuntimeSettings()
        assert s.get("nonexistent_key") is None


class TestSet:
    """RuntimeSettings.set()"""

    def test_allowlisted_key_succeeds(self):
        """白名单字段可写入。"""
        s = RuntimeSettings()
        s.set("llm_model", "custom-model")
        assert s.get("llm_model") == "custom-model"

    def test_non_allowlisted_key_raises(self):
        """非白名单字段 → ValueError。"""
        s = RuntimeSettings()
        with pytest.raises(ValueError, match="not in allowlist"):
            s.set("database_url", "sqlite:///evil.db")

    def test_sensitive_key_raises(self):
        """敏感字段（含 "KEY"）→ ValueError。"""
        s = RuntimeSettings()
        with pytest.raises(ValueError, match="sensitive"):
            s.set("api_key", "sk-123456")

    def test_invalid_temperature_raises(self):
        """temperature > 1.0 → ValueError。"""
        s = RuntimeSettings()
        with pytest.raises(ValueError, match="Invalid value"):
            s.set("llm_temperature", "1.5")

    def test_negative_temperature_raises(self):
        """temperature < 0.0 → ValueError。"""
        s = RuntimeSettings()
        with pytest.raises(ValueError, match="Invalid value"):
            s.set("llm_temperature", "-0.1")

    def test_valid_temperature_succeeds(self):
        """temperature 在 [0.0, 1.0] → 正常写入。"""
        s = RuntimeSettings()
        s.set("llm_temperature", "0.7")
        assert s.get("llm_temperature") == "0.7"

    def test_invalid_top_k_raises(self):
        """top_k > 20 → ValueError。"""
        s = RuntimeSettings()
        with pytest.raises(ValueError, match="Invalid value"):
            s.set("top_k", "100")

    def test_valid_top_k_succeeds(self):
        """top_k 在 [1, 20] → 正常写入。"""
        s = RuntimeSettings()
        s.set("top_k", "10")
        assert s.get("top_k") == "10"

    def test_invalid_retrieval_mode_raises(self):
        """retrieval_mode 非 hybrid/vector → ValueError。"""
        s = RuntimeSettings()
        with pytest.raises(ValueError, match="Invalid value"):
            s.set("retrieval_mode", "semantic")

    def test_set_and_get_roundtrip(self):
        """set 后 get 返回同一值。"""
        s = RuntimeSettings()
        s.set("llm_temperature", "0.3")
        s.set("top_k", "5")
        s.set("retrieval_mode", "vector")
        s.set("llm_model", "gpt-neo")
        assert s.get("llm_temperature") == "0.3"
        assert s.get("top_k") == "5"
        assert s.get("retrieval_mode") == "vector"
        assert s.get("llm_model") == "gpt-neo"


class TestGetAll:
    """RuntimeSettings.get_all()"""

    def test_returns_allowlist_with_no_overrides(self, monkeypatch):
        """无覆盖层时从环境变量读取。"""
        monkeypatch.setenv("llm_model", "from-env")
        s = RuntimeSettings()
        all_items = s.get_all()
        assert all_items["llm_model"] == "from-env"

    def test_override_appears_in_get_all(self, monkeypatch):
        """覆盖层值出现在 get_all() 中。"""
        monkeypatch.setenv("llm_temperature", "1.0")
        s = RuntimeSettings()
        s.set("llm_temperature", "0.3")
        all_items = s.get_all()
        assert all_items["llm_temperature"] == "0.3"  # 覆盖层优先

    def test_only_allowlist_keys_returned(self):
        """get_all() 只返回 ALLOWLIST 中的键。"""
        s = RuntimeSettings()
        all_items = s.get_all()
        assert set(all_items.keys()) == s.ALLOWLIST

    def test_sensitive_pattern_check(self):
        """敏感字段不被 `get_all()` 返回（当前 ALLOWLIST 无敏感项，但逻辑保留）。"""
        s = RuntimeSettings()
        all_items = s.get_all()
        for pattern in s.SENSITIVE_PATTERNS:
            for key in all_items:
                assert pattern not in key.upper()
