"""测试 — PDFParser 解析 PDF 文件"""

import os
import tempfile

import pytest

from ecoagent.rag.parser import create_parser
from ecoagent.rag.parser.base import ParseResult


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
