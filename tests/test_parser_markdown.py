"""测试 — MarkdownParser 解析 Markdown 文件"""

import os

from ecoagent.rag.parser import create_parser
from ecoagent.rag.parser.base import ParseResult

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
SAMPLE_MD = os.path.join(FIXTURES_DIR, "sample.md")


def test_create_parser_for_markdown():
    """create_parser('.md') 返回 DocumentConverter 实例"""
    parser = create_parser("test.md")
    assert parser.__class__.__name__ == "DocumentConverter"


def test_create_parser_for_markdown_uppercase():
    """create_parser 处理大写扩展名 .MD"""
    parser = create_parser("README.MD")
    assert parser.__class__.__name__ == "DocumentConverter"


def test_parse_returns_parse_result():
    """MarkdownParser.parse 返回 ParseResult 实例"""
    parser = create_parser("test.md")
    result = parser.parse(SAMPLE_MD)
    assert isinstance(result, ParseResult)


def test_parse_content_contains_text():
    """ParseResult.content 包含解析出的纯文本"""
    parser = create_parser("test.md")
    result = parser.parse(SAMPLE_MD)
    assert "会员权益说明" in result.content
    assert "普通会员" in result.content
    assert "黄金会员" in result.content
    assert "钻石会员" in result.content


def test_parse_content_contains_discount_info():
    """解析结果包含折扣率等表格中的文本内容"""
    parser = create_parser("test.md")
    result = parser.parse(SAMPLE_MD)
    assert "9.5" in result.content or "无折扣" in result.content


def test_parse_extracts_tables():
    """ParseResult.tables 包含从 markdown 中提取的表格"""
    parser = create_parser("test.md")
    result = parser.parse(SAMPLE_MD)
    assert len(result.tables) >= 1

    table = result.tables[0]
    assert "headers" in table
    assert "rows" in table
    assert "权益项目" in table["headers"]
    assert len(table["rows"]) >= 1


def test_parse_metadata():
    """ParseResult.metadata 包含 source 信息"""
    parser = create_parser("test.md")
    result = parser.parse(SAMPLE_MD)
    assert "source" in result.metadata
    assert "sample.md" in result.metadata["source"]


def test_parse_no_images():
    """MarkdownParser 不产生 images"""
    parser = create_parser("test.md")
    result = parser.parse(SAMPLE_MD)
    assert result.images == []


def test_parse_simple_markdown_without_tables():
    """无表格的纯 markdown 也能正常解析"""
    simple = """# Hello

This is a paragraph.

- item 1
- item 2
"""
    import tempfile

    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(simple)
        tmp_path = f.name

    try:
        parser = create_parser("simple.md")
        result = parser.parse(tmp_path)
        assert isinstance(result, ParseResult)
        assert "Hello" in result.content
        assert "paragraph" in result.content
    finally:
        os.unlink(tmp_path)


def test_parse_multiple_tables():
    """多个表格都被提取"""
    md_with_tables = """# Data

## Table 1

| A | B |
|---|---|
| 1 | 2 |

## Table 2

| X | Y |
|---|---|
| 3 | 4 |
"""
    import tempfile

    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as f:
        f.write(md_with_tables)
        tmp_path = f.name

    try:
        parser = create_parser("multi.md")
        result = parser.parse(tmp_path)
        assert len(result.tables) == 2
    finally:
        os.unlink(tmp_path)
