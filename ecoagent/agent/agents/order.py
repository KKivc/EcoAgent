"""OrderAgent — 订单售后 Worker"""

from __future__ import annotations

from ecoagent.agent.agents import WORKER_TOOLS
from ecoagent.agent.agents.base import BaseWorkerAgent
from ecoagent.infra.prompt_manager import PromptManager


class OrderAgent(BaseWorkerAgent):
    """订单售后 Worker —— 负责订单查询、取消、物流追踪等。"""

    @property
    def name(self) -> str:
        return "order"

    @property
    def system_prompt(self) -> str:
        return PromptManager().load("order")

    @property
    def available_tools(self) -> list[str]:
        return WORKER_TOOLS["order"]
