"""PolicyAgent — 政策咨询 Worker"""

from __future__ import annotations

from ecoagent.agent.agents import WORKER_TOOLS
from ecoagent.agent.agents.base import BaseWorkerAgent
from ecoagent.infra.prompt_manager import PromptManager


class PolicyAgent(BaseWorkerAgent):
    """政策咨询 Worker —— 负责退换货政策、配送说明、会员权益等。"""

    @property
    def name(self) -> str:
        return "policy"

    @property
    def system_prompt(self) -> str:
        return PromptManager().load("policy")

    @property
    def available_tools(self) -> list[str]:
        return WORKER_TOOLS["policy"]
