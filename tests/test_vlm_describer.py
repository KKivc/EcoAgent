"""Tests for VLMDescriber — Qwen-VL image description service"""

import os
import tempfile

import pytest

from ecoagent.rag.vlm_describer import VLMDescriber


def _make_test_image(tmpdir: str) -> str:
    """Create a 2×2 PNG and return its path."""
    import hashlib
    import struct
    import zlib

    # Minimal valid PNG: 2×2 RGB
    width, height = 2, 2
    raw = b""
    for y in range(height):
        raw += b"\x00"  # filter byte
        for x in range(width):
            raw += b"\xff\x00\x00"  # red pixel
    # PNG chunks
    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        c = chunk_type + data
        crc = struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
        return struct.pack(">I", len(data)) + c + crc

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )
    sha256 = hashlib.sha256(png).hexdigest()
    path = os.path.join(tmpdir, f"{sha256}.png")
    if not os.path.isfile(path):
        with open(path, "wb") as f:
            f.write(png)
    return path


@pytest.fixture
def sample_image():
    """Create a small test image and return its path."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield _make_test_image(tmpdir)


class TestVLMDescriberMissingAPI:
    """Tests when API key is NOT configured — graceful skip."""

    def test_describe_returns_empty_when_no_key(self, sample_image):
        """No API key → describe returns empty string."""
        describer = VLMDescriber(api_key="", base_url="")
        result = describer.describe(sample_image)
        assert result == ""

    def test_describe_images_does_not_modify_when_no_key(self, sample_image):
        """No API key → descriptions stay empty."""
        images = [{"path": sample_image, "description": "", "page": 1, "sha256": "abc"}]
        describer = VLMDescriber(api_key="", base_url="")
        result = describer.describe_images(images)
        assert result == images
        assert result[0]["description"] == ""


class TestVLMDescriberWithKey:
    """Tests with a configured API key (mocked HTTP)."""

    def test_describe_calls_openai_and_returns_description(self, sample_image):
        """describe() calls OpenAI client and returns the response content."""
        mock_response_text = "A red square image."
        describer = VLMDescriber(api_key="sk-test", base_url="https://test.api/v1")

        with _patch_openai(mock_response_text):
            result = describer.describe(sample_image)

        assert result == mock_response_text

    def test_describe_images_fills_descriptions(self, sample_image):
        """describe_images() fills in empty descriptions."""
        images = [
            {"path": sample_image, "description": "", "page": 1, "sha256": "abc"},
            {"path": sample_image, "description": "", "page": 2, "sha256": "def"},
        ]
        mock_text = "A red square image."
        describer = VLMDescriber(api_key="sk-test", base_url="https://test.api/v1")

        with _patch_openai(mock_text):
            result = describer.describe_images(images)

        for img in result:
            assert img["description"] == mock_text

    def test_describe_skips_already_described(self, sample_image):
        """describe_images() does NOT re-describe images that already have text."""
        images = [
            {"path": sample_image, "description": "Already described", "page": 1, "sha256": "abc"},
        ]
        describer = VLMDescriber(api_key="sk-test", base_url="https://test.api/v1")

        with _patch_openai("SHOULD NOT BE CALLED"):
            result = describer.describe_images(images)

        assert result[0]["description"] == "Already described"

    def test_describe_api_error_returns_empty(self, sample_image):
        """API error → describe returns empty string, doesn't crash."""
        describer = VLMDescriber(api_key="sk-test", base_url="https://test.api/v1")

        with _patch_openai_error():
            result = describer.describe(sample_image)

        assert result == ""

    def test_describe_non_png_image(self):
        """Non-PNG/Nonexistent image path → returns empty."""
        describer = VLMDescriber(api_key="sk-test", base_url="https://test.api/v1")
        result = describer.describe("/nonexistent/image.png")
        assert result == ""

    def test_describe_with_custom_prompt(self, sample_image):
        """Custom prompt is sent and description is returned."""
        mock_response_text = "A custom description."
        describer = VLMDescriber(
            api_key="sk-test", base_url="https://test.api/v1", model="qwen-vl-plus"
        )

        with _patch_openai(mock_response_text) as mock_client:
            result = describer.describe(sample_image, prompt="Describe in Chinese")

        assert result == mock_response_text


# ── Mock helpers ──────────────────────────────────────────────


def _patch_openai(response_text: str):
    """Monkey-patch openai.OpenAI to return a fixed response."""
    import unittest.mock as mock

    # Build a fake response chain:
    # client.chat.completions.create(...) → response → choices[0].message.content
    fake_message = mock.MagicMock()
    fake_message.content = response_text

    fake_choice = mock.MagicMock()
    fake_choice.message = fake_message

    fake_response = mock.MagicMock()
    fake_response.choices = [fake_choice]

    fake_completions = mock.MagicMock()
    fake_completions.create = mock.MagicMock(return_value=fake_response)

    fake_chat = mock.MagicMock()
    fake_chat.completions = fake_completions

    fake_client = mock.MagicMock()
    fake_client.chat = fake_chat

    patcher = mock.patch("openai.OpenAI", return_value=fake_client)
    mock_openai = patcher.start()

    # Return both the patcher so caller can stop, and fake_client for assertions
    class PatcherContext:
        def __enter__(self2):
            return fake_client

        def __exit__(self2, *args):
            patcher.stop()

    return PatcherContext()


def _patch_openai_error():
    """Monkey-patch openai.OpenAI to raise an API error."""
    import unittest.mock as mock
    from openai import APIStatusError

    fake_client = mock.MagicMock()
    fake_client.chat.completions.create.side_effect = APIStatusError(
        message="API error",
        response=mock.MagicMock(status_code=429),
        body={"error": "rate limit"},
    )

    patcher = mock.patch("openai.OpenAI", return_value=fake_client)
    patcher.start()

    class PatcherContext:
        def __enter__(self2):
            return fake_client

        def __exit__(self2, *args):
            patcher.stop()

    return PatcherContext()
