"""测试 — Prompt Manager"""

from __future__ import annotations

from pathlib import Path

import pytest

# ── 辅助：获取测试用的 prompts 目录 ──
_TEST_PROMPTS = Path(__file__).resolve().parent.parent / "ecoagent" / "infra" / "prompts"


class TestPromptManager:
    """PromptManager — 统一 Prompt 加载"""

    def test_load_router_prompt(self):
        """load("router") 返回非空字符串"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        content = pm.load("router")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_product_prompt(self):
        """load("product") 返回非空字符串"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        content = pm.load("product")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_order_prompt(self):
        """load("order") 返回非空字符串"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        content = pm.load("order")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_policy_prompt(self):
        """load("policy") 返回非空字符串"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        content = pm.load("policy")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_evaluator_prompt(self):
        """load("evaluator") 返回非空字符串"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        content = pm.load("evaluator")
        assert isinstance(content, str)
        assert len(content) > 0

    def test_load_not_found_raises(self):
        """不存在的 prompt name 抛出 FileNotFoundError"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        with pytest.raises(FileNotFoundError):
            pm.load("nonexistent_prompt_xyz")

    def test_all_prompts_returns_all_keys(self):
        """all_prompts() 返回包含全部 prompt 的字典"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        all_p = pm.all_prompts()
        assert isinstance(all_p, dict)
        assert set(all_p.keys()) == {
            "router",
            "product",
            "order",
            "policy",
            "evaluator",
            "synthesize",
            "vlm",
            "extract_system",
            "distill",
            "summarize",
        }

    def test_all_prompts_all_non_empty(self):
        """all_prompts() 中每个值都是非空字符串"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager(prompts_dir=str(_TEST_PROMPTS))
        all_p = pm.all_prompts()
        for name, content in all_p.items():
            assert len(content) > 0, f"Prompt '{name}' 为空"

    def test_custom_directory(self):
        """可以指定自定义 prompts 目录"""
        from ecoagent.infra.prompt_manager import PromptManager

        # 用临时目录存一个 prompt
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            (tmp_path / "test_prompt.md").write_text(
                "# Test Prompt\n\nhello world", encoding="utf-8"
            )
            pm = PromptManager(prompts_dir=str(tmp_path))
            content = pm.load("test_prompt")
            assert "hello world" in content

    def test_default_prompts_dir_exists(self):
        """默认 prompts 目录指向 ecoagent/infra/prompts/ 且存在"""
        from ecoagent.infra.prompt_manager import PromptManager

        pm = PromptManager()
        # 不抛异常说明默认目录存在
        content = pm.load("router")
        assert len(content) > 0
