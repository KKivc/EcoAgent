"""VLM Image Describer — calls Qwen-VL API to describe images.

Gracefully skips when no API key is configured, returning empty descriptions.
Usage:
    describer = VLMDescriber.from_config()                 # via Config/env vars
    desc = describer.describe("data/images/abc.png")
    updated = describer.describe_images(parser_result.images)

    # Or construct directly (e.g. in tests):
    describer = VLMDescriber(api_key="...", base_url="...")
"""

from __future__ import annotations

import base64
import logging
import os

from ecoagent.infra.prompt_manager import PromptManager

logger = logging.getLogger(__name__)


def _load_vlm_prompt() -> str:
    """Load VLM prompt from prompts/vlm.md, falling back to a sensible default."""
    try:
        return PromptManager().load("vlm")
    except (FileNotFoundError, OSError):
        return (
            "你是文档图片描述助手，为 RAG 检索系统生成图片的文字描述。\n"
            "先判断图片类型（表格/流程图/数据图表/产品图/截图/其他），"
            "再按对应要求描述。\n"
            "用中文输出，100字以内。\n"
            "只输出描述，不要思考过程，不要加引号。\n"
            "空白图片输出：（空白图片）"
        )


_DESCRIBE_PROMPT = _load_vlm_prompt()


class VLMDescriber:
    """Describes images using Qwen-VL via OpenAI-compatible API.

    Requires ``qwen_vl_api_key`` and ``qwen_vl_base_url`` to be configured.
    When the key is empty or unset, :meth:`describe` returns ``""`` and logs a
    warning — no API call is made.
    """

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        model: str = "qwen-vl-max",
    ):
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._client = None  # lazy init on first describe()
        self._enabled: bool = False
        self._check_enabled()

    # ── Public API ────────────────────────────────────────────

    @classmethod
    def from_config(cls) -> VLMDescriber:
        """Create a :class:`VLMDescriber` from environment configuration.

        Shortcut that calls ``load_config()`` and passes Qwen-VL settings
        to the constructor.  Use this in production code::

            describer = VLMDescriber.from_config()

        For tests, construct directly with the desired parameters.
        """
        from ecoagent.config import load_config

        cfg = load_config()
        return cls(
            api_key=cfg.qwen_vl_api_key,
            base_url=cfg.qwen_vl_base_url,
            model=cfg.qwen_vl_model,
        )

    def describe(self, image_path: str, prompt: str = _DESCRIBE_PROMPT) -> str:
        """Describe a single image file via Qwen-VL.

        Returns the generated description text, or ``""`` on failure / disabled.
        """
        if not self._enabled:
            return ""

        try:
            client = self._get_client()
        except RuntimeError:
            return ""

        if not os.path.isfile(image_path):
            logger.warning("VLM image not found: %s", image_path)
            return ""

        try:
            with open(image_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("utf-8")

            response = client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{b64}"
                                },
                            },
                        ],
                    }
                ],
                max_tokens=512,
            )
            return response.choices[0].message.content or ""
        except Exception as exc:
            logger.warning("VLM description failed for %s: %s", image_path, exc)
            return ""

    def describe_images(self, images: list[dict]) -> list[dict]:
        """Describe all images whose ``description`` is empty, **in-place**.

        Each image dict must contain ``"path"`` (str). The ``"description"``
        field is updated with the VLM-generated text.
        """
        for img in images:
            if not img.get("description"):
                desc = self.describe(img["path"])
                if desc:
                    img["description"] = desc
        return images

    # ── Internals ─────────────────────────────────────────────

    def _check_enabled(self) -> None:
        """Check configuration once and cache the result.

        Logs a warning only at construction time, not on every call.
        """
        if not self._api_key:
            logger.warning(
                "Qwen-VL API key not set; image descriptions will be empty. "
                "Set QWEN_VL_API_KEY env var to enable."
            )
        elif not self._base_url:
            logger.warning(
                "Qwen-VL base URL not set; image descriptions will be empty. "
                "Set QWEN_VL_BASE_URL env var to enable."
            )
        else:
            self._enabled = True

    def _get_client(self):
        """Lazy-initialize the OpenAI client."""
        if self._client is None:
            import openai

            self._client = openai.OpenAI(
                api_key=self._api_key, base_url=self._base_url
            )
        return self._client
