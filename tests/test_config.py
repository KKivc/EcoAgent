"""测试 — config.py"""

from ecoagent.config import Config, load_config


class TestLoadConfig:
    """load_config() 行为验证"""

    def test_config_loads_env(self, monkeypatch):
        """环境变量正确映射到 Config 字段"""
        monkeypatch.setenv("OPENCODE_API_KEY", "sk-test")
        monkeypatch.setenv("LLM_BASE_URL", "https://test.api.com/v1")
        monkeypatch.setenv("LLM_MODEL", "test-model")
        monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///test.db")

        cfg = load_config()
        assert cfg.llm_api_key == "sk-test"
        assert cfg.llm_base_url == "https://test.api.com/v1"
        assert cfg.llm_model == "test-model"
        assert cfg.database_url == "sqlite+aiosqlite:///test.db"

    def test_config_missing_key_uses_default(self, clear_env):
        """未设置环境变量时使用默认值"""
        cfg = load_config()
        assert cfg.llm_api_key == ""
        assert cfg.llm_base_url == "https://opencode.ai/zen/go/v1"
        assert cfg.llm_model == "deepseek-v4-flash"
        assert cfg.database_url == "sqlite+aiosqlite:///data/ecoagent.db?mode=wal"

    def test_config_dataclass_defaults(self):
        """Config dataclass 默认值与 load_config() 一致"""
        cfg = Config()
        assert cfg.llm_api_key == ""
        assert cfg.llm_base_url == "https://opencode.ai/zen/go/v1"
        assert cfg.llm_model == "deepseek-v4-flash"
