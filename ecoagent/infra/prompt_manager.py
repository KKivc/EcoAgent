"""Prompt 管理器 — 统一加载 Prompt 模板"""

from __future__ import annotations

from pathlib import Path


class PromptManager:
    """统一 Prompt 加载。

    从 prompts/ 目录加载 .md prompt 文件。
    默认路径: ecoagent/infra/prompts/

    用法:
        pm = PromptManager()
        router_prompt = pm.load("router")
        all_prompts = pm.all_prompts()
    """

    def __init__(self, prompts_dir: str | Path | None = None):
        """初始化 PromptManager。

        Args:
            prompts_dir: 自定义 prompts 目录路径。
                        None 时使用默认路径（ecoagent/infra/prompts/）。
        """
        if prompts_dir is None:
            self._prompts_dir = Path(__file__).resolve().parent / "prompts"
        else:
            self._prompts_dir = Path(prompts_dir)

    def load(self, name: str) -> str:
        """加载指定名称的 prompt 文件。

        Args:
            name: 文件名（不含 .md 后缀），如 "router"、"product"

        Returns:
            prompt 文本内容（去除首尾空白）

        Raises:
            FileNotFoundError: 文件不存在
        """
        path = self._prompts_dir / f"{name}.md"
        if not path.exists():
            raise FileNotFoundError(f"Prompt not found: {name} (path: {path})")
        return path.read_text(encoding="utf-8").strip()

    def all_prompts(self) -> dict[str, str]:
        """加载所有 prompt 文件。

        Returns:
            {name: content, ...} 字典
        """
        if not self._prompts_dir.exists():
            return {}

        prompts: dict[str, str] = {}
        for path in sorted(self._prompts_dir.glob("*.md")):
            name = path.stem  # 去掉 .md 后缀
            prompts[name] = path.read_text(encoding="utf-8").strip()
        return prompts
