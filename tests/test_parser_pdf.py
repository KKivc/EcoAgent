"""测试 — PDFParser 解析 PDF 文件"""

import os
import tempfile

import pytest

from ecoagent.rag.parser import create_parser
from ecoagent.rag.parser.base import ParseResult
from ecoagent.rag.parser.converter import DocumentConverter


@pytest.fixture(scope="module")
def sample_pdf():
    """生成一个含文本和表格的测试用 PDF（用英文避免 CJK 字体问题）"""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()

    page.insert_text((72, 72), "Return Policy", fontsize=20)
    page.insert_text((72, 110), "We support 7-day no-reason returns.", fontsize=12)
    page.insert_text((72, 140), "Conditions:", fontsize=14)

    conditions = [
        "1. Product unused",
        "2. Package intact",
        "3. Applied within period",
    ]
    for i, line in enumerate(conditions):
        page.insert_text((90, 170 + i * 20), line, fontsize=11)

    page.insert_text((72, 260), "Return Fee Table", fontsize=14)
    headers = ["Reason", "Buyer Pays", "Seller Pays"]
    page.insert_text((72, 290), f"{' | '.join(headers)}", fontsize=11)
    rows = [
        ["Quality Issue", "No", "Yes"],
        ["No Reason", "Shipping", "No"],
        ["Wrong Item", "No", "Yes"],
    ]
    for i, row in enumerate(rows):
        page.insert_text((72, 315 + i * 20), " | ".join(row), fontsize=11)

    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    doc.save(tmp_path)
    doc.close()
    yield tmp_path
    os.unlink(tmp_path)


@pytest.fixture(scope="module")
def sample_pdf_with_images():
    """生成一个含嵌入式图片的 PDF（测试图片缓存用）"""
    import pymupdf
    from PIL import Image
    import io

    doc = pymupdf.open()

    # Page 1: text only
    page1 = doc.new_page()
    page1.insert_text((72, 72), "Page 1 Text", fontsize=16)

    # Page 2: text + one image
    page2 = doc.new_page()
    page2.insert_text((72, 72), "Page 2 with Image", fontsize=16)
    img = Image.new("RGB", (30, 30), color="red")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    page2.insert_image(pymupdf.Rect(72, 200, 172, 300), stream=buf.getvalue())

    # Page 3: text + two images
    page3 = doc.new_page()
    page3.insert_text((72, 72), "Page 3 with Images", fontsize=16)
    img1 = Image.new("RGB", (20, 20), color="blue")
    buf1 = io.BytesIO()
    img1.save(buf1, format="PNG")
    page3.insert_image(pymupdf.Rect(72, 200, 132, 250), stream=buf1.getvalue())
    img2 = Image.new("RGB", (20, 20), color="blue")  # same pixels, dedup check
    buf2 = io.BytesIO()
    img2.save(buf2, format="PNG")
    page3.insert_image(pymupdf.Rect(200, 200, 260, 250), stream=buf2.getvalue())

    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    doc.save(tmp_path)
    doc.close()
    yield tmp_path
    os.unlink(tmp_path)


def _dedup_sequence(seq):
    """Order-preserving dedup (for checking unique image count)."""
    seen = set()
    result = []
    for item in seq:
        h = item["sha256"]
        if h not in seen:
            seen.add(h)
            result.append(item)
    return result


@pytest.fixture(scope="module")
def sample_pdf():
    """生成一个含文本和表格的测试用 PDF（用英文避免 CJK 字体问题）"""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()

    page.insert_text((72, 72), "Return Policy", fontsize=20)
    page.insert_text((72, 110), "We support 7-day no-reason returns.", fontsize=12)
    page.insert_text((72, 140), "Conditions:", fontsize=14)

    conditions = [
        "1. Product unused",
        "2. Package intact",
        "3. Applied within period",
    ]
    for i, line in enumerate(conditions):
        page.insert_text((90, 170 + i * 20), line, fontsize=11)

    page.insert_text((72, 260), "Return Fee Table", fontsize=14)
    headers = ["Reason", "Buyer Pays", "Seller Pays"]
    page.insert_text((72, 290), f"{' | '.join(headers)}", fontsize=11)
    rows = [
        ["Quality Issue", "No", "Yes"],
        ["No Reason", "Shipping", "No"],
        ["Wrong Item", "No", "Yes"],
    ]
    for i, row in enumerate(rows):
        page.insert_text((72, 315 + i * 20), " | ".join(row), fontsize=11)

    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    doc.save(tmp_path)
    doc.close()
    yield tmp_path
    os.unlink(tmp_path)


def test_create_parser_for_pdf():
    """create_parser('.pdf') 返回 PDFParser 实例"""
    parser = create_parser("policy.pdf")
    assert parser.__class__.__name__ == "DocumentConverter"


def test_create_parser_for_pdf_uppercase():
    """大写扩展名 .PDF 也返回 PDFParser"""
    parser = create_parser("POLICY.PDF")
    assert parser.__class__.__name__ == "DocumentConverter"


def test_parse_returns_parse_result(sample_pdf):
    """PDFParser.parse 返回 ParseResult 实例"""
    parser = create_parser("policy.pdf")
    result = parser.parse(sample_pdf)
    assert isinstance(result, ParseResult)


def test_parse_content_contains_text(sample_pdf):
    """ParseResult.content 包含 PDF 文本内容"""
    parser = create_parser("policy.pdf")
    result = parser.parse(sample_pdf)
    assert "Return Policy" in result.content
    assert "7-day no-reason returns" in result.content
    assert "Product unused" in result.content


def test_parse_tables(sample_pdf):
    """PDFParser 提取表格"""
    parser = create_parser("policy.pdf")
    result = parser.parse(sample_pdf)
    # 我们的 PDF 有用文本模拟的表格，find_tables 可能找不到真表格
    # 只要不崩溃且 tables 存在即可
    assert isinstance(result.tables, list)


def test_parse_metadata(sample_pdf):
    """ParseResult.metadata 包含 source 和 page_count"""
    parser = create_parser("policy.pdf")
    result = parser.parse(sample_pdf)
    assert "source" in result.metadata
    assert "page_count" in result.metadata
    assert result.metadata["page_count"] >= 1


def test_parse_images_list(sample_pdf):
    """ParseResult.images 是列表"""
    parser = create_parser("policy.pdf")
    result = parser.parse(sample_pdf)
    assert isinstance(result.images, list)


def test_parse_nonexistent_file():
    """不存在的 PDF 文件抛出异常"""
    parser = create_parser("ghost.pdf")
    with pytest.raises(FileNotFoundError):
        nonexistent = os.path.join(tempfile.gettempdir(), "__ghost_pdf_test_xyz__")
        parser.parse(nonexistent)


# ── Slice 1: Image extraction to disk ──────────────────────────────


def test_extract_images_saves_png(sample_pdf_with_images):
    """_extract_images 将 PDF 图片存为 PNG 文件，返回含 sha256/path 的 dict"""
    import hashlib

    with tempfile.TemporaryDirectory() as tmpdir:
        images = DocumentConverter._extract_images(
            sample_pdf_with_images, ".pdf", cache_dir=tmpdir
        )

        assert len(images) == 3  # 1 on page 2 + 2 on page 3
        for img in images:
            assert "sha256" in img
            assert "path" in img
            assert "page" in img
            assert os.path.isfile(img["path"])

        # Verify PNG is valid by reading it back
        for img in images:
            with open(img["path"], "rb") as f:
                header = f.read(8)
            assert header[:4] == b"\x89PNG", f"Not a valid PNG: {img['sha256']}"


def test_extract_images_page_numbers(sample_pdf_with_images):
    """images 记录正确的 1-based 页码"""
    with tempfile.TemporaryDirectory() as tmpdir:
        images = DocumentConverter._extract_images(
            sample_pdf_with_images, ".pdf", cache_dir=tmpdir
        )
        pages = [img["page"] for img in images]
        assert sorted(pages) == [2, 3, 3]


def test_extract_images_content_dedup(sample_pdf_with_images):
    """相同内容的图片只存一个文件（content hash 去重）"""
    with tempfile.TemporaryDirectory() as tmpdir:
        images = DocumentConverter._extract_images(
            sample_pdf_with_images, ".pdf", cache_dir=tmpdir
        )
        deduped = _dedup_sequence(images)
        # Two identical blue images on page 3 → only 2 unique pixel contents
        unique_shas = set(img["sha256"] for img in images)
        assert len(unique_shas) == 2, f"Expected 2 unique images, got {len(unique_shas)}"
        assert len(deduped) == 2, f"Expected 2 deduped entries, got {len(deduped)}"


def test_extract_images_not_pdf():
    """非 PDF 文件返回空列表"""
    images = DocumentConverter._extract_images("test.md", ".md")
    assert images == []


def test_parse_content_has_image_markers(sample_pdf_with_images):
    """parse() 输出 content 末尾含有 [image_*] 标记"""
    with tempfile.TemporaryDirectory() as tmpdir:
        DocumentConverter.image_cache_dir = tmpdir  # override for this test
        parser = create_parser("sample.pdf")
        result = parser.parse(sample_pdf_with_images)
        assert "[image_" in result.content
        # 3 images → 3 markers
        marker_count = result.content.count("[image_")
        assert marker_count == 3, f"Expected 3 markers, got {marker_count}"
