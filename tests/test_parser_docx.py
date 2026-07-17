"""测试 — DocxParser 解析 Word 文档"""

import os
import tempfile

import pytest

from ecoagent.rag.parser import create_parser
from ecoagent.rag.parser.base import ParseResult


@pytest.fixture(scope="module")
def sample_docx():
    """生成一个含段落和表格的测试用 Word 文档"""
    from docx import Document

    doc = Document()
    doc.add_heading("产品使用说明", level=1)
    doc.add_paragraph("感谢您购买本产品。在使用前请仔细阅读以下说明。")
    doc.add_heading("安全须知", level=2)
    doc.add_paragraph("1. 请勿在潮湿环境下使用。")
    doc.add_paragraph("2. 请勿拆解机身。")
    doc.add_paragraph("3. 如有异常请立即停止使用。")

    doc.add_heading("产品参数", level=2)
    table = doc.add_table(rows=3, cols=3)
    table.style = "Table Grid"

    # 写入表头
    for i, header in enumerate(["参数", "值", "单位"]):
        table.rows[0].cells[i].text = header

    # 写入数据行
    data = [
        ["重量", "200", "克"],
        ["尺寸", "15x10x5", "厘米"],
    ]
    for row_idx, row_data in enumerate(data, start=1):
        for col_idx, val in enumerate(row_data):
            table.rows[row_idx].cells[col_idx].text = val

    fd, tmp_path = tempfile.mkstemp(suffix=".docx")
    os.close(fd)
    doc.save(tmp_path)
    yield tmp_path
    os.unlink(tmp_path)


def test_create_parser_for_docx():
    """create_parser('.docx') 返回 DocxParser 实例"""
    parser = create_parser("manual.docx")
    assert parser.__class__.__name__ == "DocumentConverter"


def test_create_parser_for_doc():
    """create_parser('.doc') 也返回 DocxParser 实例"""
    parser = create_parser("old_manual.doc")
    assert parser.__class__.__name__ == "DocumentConverter"


def test_parse_returns_parse_result(sample_docx):
    """DocxParser.parse 返回 ParseResult 实例"""
    parser = create_parser("manual.docx")
    result = parser.parse(sample_docx)
    assert isinstance(result, ParseResult)


def test_parse_content_contains_text(sample_docx):
    """ParseResult.content 包含 Word 段落文本"""
    parser = create_parser("manual.docx")
    result = parser.parse(sample_docx)
    assert "产品使用说明" in result.content
    assert "感谢您购买本产品" in result.content
    assert "请勿在潮湿环境下使用" in result.content


def test_parse_extracts_tables(sample_docx):
    """ParseResult.tables 包含 Word 文档中的表格"""
    parser = create_parser("manual.docx")
    result = parser.parse(sample_docx)
    assert len(result.tables) >= 1

    table = result.tables[0]
    assert "headers" in table
    assert "rows" in table
    assert "参数" in table["headers"]
    assert len(table["rows"]) >= 1


def test_parse_tables_data(sample_docx):
    """表格数据正确提取"""
    parser = create_parser("manual.docx")
    result = parser.parse(sample_docx)
    table = result.tables[0]
    weight_row = table["rows"][0]
    assert any("200" in str(cell) for cell in weight_row)


def test_parse_no_images(sample_docx):
    """DocxParser 不产生 images"""
    parser = create_parser("manual.docx")
    result = parser.parse(sample_docx)
    assert result.images == []


def test_parse_metadata(sample_docx):
    """ParseResult.metadata 包含 source"""
    parser = create_parser("manual.docx")
    result = parser.parse(sample_docx)
    assert "source" in result.metadata


def test_parse_nonexistent_file():
    """不存在的 docx 文件抛出异常"""
    parser = create_parser("ghost.docx")
    with pytest.raises(FileNotFoundError):
        nonexistent = os.path.join(tempfile.gettempdir(), "__ghost_docx_test_xyz__")
        parser.parse(nonexistent)
