#!/usr/bin/env python3
"""
飞书文档解析脚本

用法:
    python parse_feishu_doc.py <input_file> <output_file>

功能:
    1. 解析双重嵌套的飞书文档 JSON
    2. 提取文本内容并转换为 Markdown
    3. 移除正文中的 URL
    4. 提取副标题
"""

import json
import re
import sys
from pathlib import Path


def extract_text_from_block(block: dict) -> str:
    """从 block 中提取文本"""
    block_type = block.get('block_type')
    text = ""

    if block_type == 2:  # text
        text_obj = block.get('text', {})
        elements = text_obj.get('elements', [])
        for elem in elements:
            text_run = elem.get('text_run', {})
            text += text_run.get('content', '')
    elif block_type == 4:  # heading2
        heading_obj = block.get('heading2', {})
        elements = heading_obj.get('elements', [])
        for elem in elements:
            text_run = elem.get('text_run', {})
            text += text_run.get('content', '')
        text = "## " + text
    elif block_type == 5:  # heading3
        heading_obj = block.get('heading3', {})
        elements = heading_obj.get('elements', [])
        for elem in elements:
            text_run = elem.get('text_run', {})
            text += text_run.get('content', '')
        text = "### " + text
    elif block_type == 6:  # heading4
        heading_obj = block.get('heading4', {})
        elements = heading_obj.get('elements', [])
        for elem in elements:
            text_run = elem.get('text_run', {})
            text += text_run.get('content', '')
        text = "#### " + text
    elif block_type == 19:  # bullet list
        text_obj = block.get('bullet_list', {}).get('text', {})
        elements = text_obj.get('elements', [])
        for elem in elements:
            text_run = elem.get('text_run', {})
            text += text_run.get('content', '')
        text = "- " + text

    return text


def parse_feishu_document(input_file: str, output_file: str) -> dict:
    """
    解析飞书文档 JSON 并保存为 Markdown

    返回:
        {
            "title": "文档标题",
            "subtitle": "副标题",
            "line_count": 行数,
            "content_length": 内容长度,
            "output_file": 输出文件路径
        }
    """
    input_path = Path(input_file)
    output_path = Path(output_file)

    # 读取外层 JSON
    with open(input_path, 'r', encoding='utf-8') as f:
        outer_data = json.load(f)

    # 解析双重嵌套的 JSON
    inner_json_str = outer_data[0]['text']
    blocks = json.loads(inner_json_str)

    # 提取所有文本块
    markdown_lines = []
    for block in blocks:
        if block['block_type'] in [2, 4, 5, 6, 19]:
            text = extract_text_from_block(block)
            if text.strip():
                markdown_lines.append(text)

    # 合并文本
    markdown_content = "\n\n".join(markdown_lines)

    # 移除正文中的 URL（保留标题）
    lines = markdown_content.split('\n')
    cleaned_lines = []
    for line in lines:
        if line.startswith('#'):
            cleaned_lines.append(line)
        else:
            cleaned_lines.append(re.sub(r'https?://\S+', '', line))

    markdown_content = '\n'.join(cleaned_lines)

    # 提取副标题（第一个 ## 标题）
    subtitle = ""
    for line in markdown_lines[:10]:
        if line.startswith('## ') and not line.startswith('## 大模型'):
            subtitle = line.replace('## ', '').strip()[:20]
            break

    if not subtitle:
        for line in markdown_lines[:20]:
            if line.startswith('##'):
                subtitle = line.replace('#', '').strip()[:20]
                break

    # 从文件名或内容推断标题
    title_match = re.search(r'(\d{4}-\d{2}-\d{2})', output_path.stem)
    if title_match:
        title = f"大模型动态{title_match.group(1)}"
    else:
        title = output_path.stem

    # 添加标题
    full_content = f"# {title}\n\n{markdown_content}"

    # 确保输出目录存在
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 保存文件
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(full_content)

    return {
        "title": title,
        "subtitle": subtitle,
        "line_count": len(markdown_lines),
        "content_length": len(full_content),
        "output_file": str(output_path)
    }


def main():
    if len(sys.argv) < 3:
        print("用法: python parse_feishu_doc.py <input_file> <output_file>")
        sys.exit(1)

    input_file = sys.argv[1]
    output_file = sys.argv[2]

    result = parse_feishu_document(input_file, output_file)

    print(f"✅ Markdown 文件已保存: {result['output_file']}")
    print(f"📄 标题: {result['title']}")
    print(f"📝 副标题: {result['subtitle']}")
    print(f"📊 内容长度: {result['content_length']} 字符")

    # 输出 JSON 供后续脚本使用
    print("\n---JSON---")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
