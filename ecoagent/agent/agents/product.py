"""ProductAgent — 商品咨询 Worker"""

from __future__ import annotations

from ecoagent.agent.agents import WORKER_TOOLS
from ecoagent.agent.agents.base import BaseWorkerAgent
from ecoagent.infra.prompt_manager import PromptManager


class ProductAgent(BaseWorkerAgent):
    """商品咨询 Worker —— 负责商品搜索、详情、比价等。"""

    @property
    def name(self) -> str:
        return "product"

    @property
    def system_prompt(self) -> str:
        return PromptManager().load("product")

    @property
    def available_tools(self) -> list[str]:
        return WORKER_TOOLS["product"]
