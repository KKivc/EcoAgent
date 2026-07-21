"""路由规则引擎 — Level 1（零 LLM）规则匹配。

Supervisor 路由第一层：通过声明式规则（问候/关键词/正则）直接匹配用户意图，
命中规则且唯一意图时立刻返回，不调 LLM。

规则匹配顺序 = 优先级顺序（先问候、再关键词、再正则）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal


RuleType = Literal["greeting", "keyword", "regex"]


@dataclass
class RoutingRule:
    """单条路由规则。

    Attributes:
        name: 规则唯一名称（如 "greeting", "keyword_order"）。
        rule_type: 规则类型（greeting / keyword / regex）。
        patterns: 匹配模式列表。greeting/keyword 为子串列表，regex 为正则列表。
        decision: 匹配后的路由决策（product / order / policy / general）。
    """

    name: str
    rule_type: RuleType
    patterns: list[str] = field(default_factory=list)
    decision: str = "general"


@dataclass
class RoutingMatch:
    """规则匹配结果。

    Attributes:
        decision: 路由决策（product / order / policy / general）。
        rule_name: 匹配的规则名称。
        rule_type: 匹配的规则类型。
        matched_pattern: 实际命中的模式（用于调试和 Trace）。
    """

    decision: str
    rule_name: str
    rule_type: str
    matched_pattern: str


# ── 默认规则集 ──────────────────────────────────────────


def _default_greeting_rules() -> list[RoutingRule]:
    """问候/感谢规则 —— 匹配无业务意图的社交性输入。"""
    return [
        RoutingRule(
            name="greeting",
            rule_type="greeting",
            patterns=[
                "你好",
                "您好",
                "嗨",
                "早上好",
                "下午好",
                "晚上好",
                "hello",
                "hi",
                "hey",
                "谢谢",
                "感谢",
                "多谢",
                "再见",
                "拜拜",
                "bye",
            ],
            decision="general",
        ),
    ]


def _default_keyword_rules() -> list[RoutingRule]:
    """关键词规则 —— 通过业务关键词直接判断意图。"""
    return [
        RoutingRule(
            name="keyword_order",
            rule_type="keyword",
            patterns=[
                "订单",
                "物流",
                "快递",
                "退货",
                "换货",
                "取消",
                "退款",
                "售后",
                "退钱",
                "催发货",
                "查快递",
                "物流信息",
                "发货",
            ],
            decision="order",
        ),
        RoutingRule(
            name="keyword_product",
            rule_type="keyword",
            patterns=[
                "商品",
                "产品",
                "价格",
                "多少钱",
                "会员",
                "等级",
                "库存",
                "搜索",
                "推荐",
                "比价",
                "详情",
                "品牌",
            ],
            decision="product",
        ),
        RoutingRule(
            name="keyword_policy",
            rule_type="keyword",
            patterns=[
                "政策",
                "规定",
                "规则",
                "说明",
                "赔偿",
                "保修",
                "质保",
                "售后政策",
                "配送说明",
            ],
            decision="policy",
        ),
    ]


def _default_regex_rules() -> list[RoutingRule]:
    """正则规则 —— 匹配复杂但模式固定的表达。"""
    return [
        RoutingRule(
            name="regex_return_exchange_policy",
            rule_type="regex",
            patterns=[
                r"退.*货.*政策",
                r"换.*货.*规定",
                r"退.*换.*政策",
                r"赔偿.*标准",
            ],
            decision="policy",
        ),
    ]


def build_rules(
    greeting_rules: list[RoutingRule] | None = None,
    keyword_rules: list[RoutingRule] | None = None,
    regex_rules: list[RoutingRule] | None = None,
) -> list[RoutingRule]:
    """构建完整规则集。

    规则按优先级排列：greeting > keyword > regex。
    可通过参数注入自定义规则覆盖默认集。

    Args:
        greeting_rules: 自定义问候规则（None 则使用默认）。
        keyword_rules: 自定义关键词规则（None 则使用默认）。
        regex_rules: 自定义正则规则（None 则使用默认）。

    Returns:
        按优先级排序的规则列表。
    """
    rules: list[RoutingRule] = []

    if greeting_rules is not None:
        rules.extend(greeting_rules)
    else:
        rules.extend(_default_greeting_rules())

    if keyword_rules is not None:
        rules.extend(keyword_rules)
    else:
        rules.extend(_default_keyword_rules())

    if regex_rules is not None:
        rules.extend(regex_rules)
    else:
        rules.extend(_default_regex_rules())

    return rules


# ── 匹配引擎 ────────────────────────────────────────────


def _match_greeting(text: str, rule: RoutingRule) -> str | None:
    """问候规则：精确子串匹配（忽略大小写）。"""
    lower = text.lower()
    for pattern in rule.patterns:
        if pattern.lower() in lower:
            return pattern
    return None


def _match_keyword(text: str, rule: RoutingRule) -> str | None:
    """关键词规则：子串匹配（忽略大小写）。"""
    lower = text.lower()
    for pattern in rule.patterns:
        if pattern.lower() in lower:
            return pattern
    return None


def _match_regex(text: str, rule: RoutingRule) -> str | None:
    """正则规则：正则匹配。"""
    for pattern in rule.patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return pattern
    return None


_MATCHERS = {
    "greeting": _match_greeting,
    "keyword": _match_keyword,
    "regex": _match_regex,
}


def apply_rules(text: str, rules: list[RoutingRule]) -> RoutingMatch | None:
    """对输入文本逐条应用规则，返回第一个匹配结果。

    Args:
        text: 用户输入文本。
        rules: 按优先级排序的规则列表。

    Returns:
        RoutingMatch（匹配成功）或 None（无规则匹配）。
    """
    if not text or not text.strip():
        return None

    cleaned = text.strip()
    for rule in rules:
        matcher = _MATCHERS.get(rule.rule_type)
        if matcher is None:
            continue

        matched = matcher(cleaned, rule)
        if matched is not None:
            return RoutingMatch(
                decision=rule.decision,
                rule_name=rule.name,
                rule_type=rule.rule_type,
                matched_pattern=matched,
            )

    return None


__all__ = [
    "RoutingRule",
    "RoutingMatch",
    "build_rules",
    "apply_rules",
]
