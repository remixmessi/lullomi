"""仅从模板读取静态文本与变量名，不执行表达式或对插入的内容再次求值。"""

import re

from jinja2 import Environment, TemplateError, nodes

from common.db import Problem, encode, require

_parser = Environment(keep_trailing_newline=True)


def segments(text):
    require(isinstance(text, str) and len(text) <= 100000, 422, "invalid_template")
    require("{%" not in text and "{#" not in text, 422, "invalid_template")
    # 解析前先限制语法与数量，避免把复杂表达式交给模板解析器。
    require(
        text.count("{{") <= 100 and "{{" not in re.sub(r"\{\{\s*\w+\s*\}\}", "", text),
        422,
        "invalid_template",
    )
    try:
        tree = _parser.parse(text)
    except TemplateError:
        raise Problem(422, "invalid_template") from None
    for block in tree.body:
        require(isinstance(block, nodes.Output), 422, "invalid_template")
        for value in block.nodes:
            require(isinstance(value, (nodes.TemplateData, nodes.Name)), 422, "invalid_template")
            yield value


def validate_prompt(text):
    list(segments(text))


def render_prompt(text, values):
    if text is None:
        return None
    parts = []
    length = 0
    for value in segments(text):
        if isinstance(value, nodes.Name):
            require(value.name in values, 422, "missing_input")
            replacement = values[value.name]
            piece = replacement if isinstance(replacement, str) else encode(replacement)
        else:
            piece = value.data
        length += len(piece)
        require(length <= 100000, 422, "template_too_long")
        parts.append(piece)
    return "".join(parts)
