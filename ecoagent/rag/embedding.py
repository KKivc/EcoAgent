"""EmbeddingService — 基于 OpenAI 兼容 API 的文本嵌入服务。

用法:
    service = EmbeddingService.from_config()
    vec = service.embed("退货政策是什么")
    vecs = service.embed_batch(["退货政策", "退款流程"])

无 API key 时 graceful skip，返回空列表并记录警告。
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "BAAI/bge-large-zh-v1.5"


class EmbeddingService:
    """文本嵌入服务，基于 OpenAI 兼容 API。

    Args:
        api_key: API key。为空时服务 disabled，embed() 返回空列表。
        base_url: API base URL。有 api_key 时必填。
        model: 嵌入模型名称。默认 ``BAAI/bge-large-zh-v1.5``。
        embedding_dimension: 期望的向量维度（可选）。未指定时从 API
            响应获取第一个 embedding 的长度。
        http_client: 可选的 ``httpx.Client``。用于测试注入 mock 客户
            端。生产环境无需传入，SDK 会自行创建。
    """

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = _DEFAULT_MODEL,
        embedding_dimension: int | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self.embedding_dimension = embedding_dimension
        self._client: Any = None  # lazy init
        self._http_client = http_client
        self._enabled: bool = False
        self._check_config()

    # ── Public API ────────────────────────────────────────────

    @classmethod
    def from_config(cls) -> EmbeddingService:
        """从环境配置创建 EmbeddingService。

        快捷方法，内部调用 ``load_config()`` 读取 embedding 配置。
        """
        from ecoagent.config import load_config

        cfg = load_config()
        return cls(
            api_key=cfg.embedding_api_key,
            base_url=cfg.embedding_base_url,
            model=cfg.embedding_model,
        )

    def embed(self, text: str) -> list[float]:
        """将单个文本转为向量。

        返回维度为 ``embedding_dimension``（或 API 实际返回的维度）
        的 float 列表。

        Args:
            text: 输入文本。

        Returns:
            向量 ``list[float]``。当服务 disabled 时返回空列表。
        """
        if not self._enabled:
            return []
        client = self._get_client()
        try:
            response = client.embeddings.create(input=text, model=self.model)
            vec = response.data[0].embedding or []
            return list(vec)
        except Exception as exc:
            logger.warning("Embedding failed: %s", exc)
            return []

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量将文本列表转为向量。

        Args:
            texts: 输入文本列表。

        Returns:
            向量列表 ``list[list[float]]``。当服务 disabled 时返回空列表。
        """
        if not self._enabled:
            return []
        if not texts:
            return []
        client = self._get_client()
        try:
            response = client.embeddings.create(input=texts, model=self.model)
            # 按输入顺序排列结果
            ordered = sorted(response.data, key=lambda x: x.index)
            return [list(item.embedding) for item in ordered]
        except Exception as exc:
            logger.warning("Batch embedding failed: %s", exc)
            return []

    # ── Internals ─────────────────────────────────────────────

    def _check_config(self) -> None:
        """检查配置，决定是否启用服务。"""
        if not self.api_key:
            logger.warning(
                "Embedding API key is not set; embedding will be skipped. "
                "Set EMBEDDING_API_KEY env var to enable."
            )
            self._enabled = False
        elif not self.base_url:
            raise ValueError(
                "embedding_base_url is required when api_key is provided. "
                "Set EMBEDDING_BASE_URL env var."
            )
        else:
            self._enabled = True

    def _get_client(self):
        """延迟初始化 OpenAI 客户端。"""
        if self._client is None:
            import openai

            kwargs = {
                "api_key": self.api_key,
                "base_url": self.base_url,
            }
            if self._http_client is not None:
                kwargs["http_client"] = self._http_client
            self._client = openai.OpenAI(**kwargs)
        return self._client
