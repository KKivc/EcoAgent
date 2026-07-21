"""Tests — Router Rules Engine (Level 1, zero-LLM routing)"""

from __future__ import annotations

import pytest

from ecoagent.infra.router_rules import (
    RoutingRule,
    RoutingMatch,
    apply_rules,
    build_rules,
)


class TestRoutingRuleDataclass:
    """RoutingRule 数据类基本功能。"""

    def test_greeting_rule_creation(self):
        """问候规则可创建。"""
        rule = RoutingRule(
            name="greeting",
            rule_type="greeting",
            patterns=["你好", "您好"],
            decision="general",
        )
        assert rule.name == "greeting"
        assert rule.rule_type == "greeting"
        assert rule.patterns == ["你好", "您好"]

    def test_keyword_rule_creation(self):
        """关键词规则可创建。"""
        rule = RoutingRule(
            name="order_query",
            rule_type="keyword",
            patterns=["订单", "物流"],
            decision="order",
        )
        assert rule.decision == "order"

    def test_regex_rule_creation(self):
        """正则规则可创建。"""
        rule = RoutingRule(
            name="return_policy",
            rule_type="regex",
            patterns=[r"退.*货.*政策", r"换货.*规定"],
            decision="policy",
        )
        assert rule.rule_type == "regex"


class TestBuildRules:
    """build_rules 默认规则集。"""

    def test_build_rules_returns_list(self):
        """build_rules 返回 RoutingRule 列表。"""
        rules = build_rules()
        assert isinstance(rules, list)
        assert len(rules) > 0

    def test_build_rules_contains_greeting(self):
        """默认规则包含问候规则。"""
        rules = build_rules()
        types = {r.rule_type for r in rules}
        assert "greeting" in types

    def test_build_rules_contains_keyword(self):
        """默认规则包含关键词规则。"""
        rules = build_rules()
        types = {r.rule_type for r in rules}
        assert "keyword" in types

    def test_build_rules_contains_regex(self):
        """默认规则包含正则规则。"""
        rules = build_rules()
        types = {r.rule_type for r in rules}
        assert "regex" in types

    def test_build_rules_have_required_fields(self):
        """每个规则都有 name / rule_type / patterns / decision。"""
        rules = build_rules()
        for rule in rules:
            assert rule.name
            assert rule.rule_type in ("greeting", "keyword", "regex")
            assert isinstance(rule.patterns, list)
            assert len(rule.patterns) > 0
            assert rule.decision


class TestApplyRules:
    """apply_rules 路由匹配逻辑。"""

    def _rules(self):
        return build_rules()

    def test_greeting_hello_matches(self):
        """"你好" 匹配问候规则 → general。"""
        match = apply_rules("你好", self._rules())
        assert match is not None
        assert match.decision == "general"
        assert match.rule_name == "greeting"

    def test_greeting_variants_match(self):
        """"您好" 也匹配问候。"""
        match = apply_rules("您好，请问有什么可以帮助您的？", self._rules())
        assert match is not None
        assert match.decision == "general"

    def test_keyword_order_matches(self):
        """包含"订单" → order。"""
        match = apply_rules("查一下我的订单", self._rules())
        assert match is not None
        assert match.decision == "order"

    def test_keyword_product_matches(self):
        """包含"商品" → product。"""
        match = apply_rules("这个商品多少钱", self._rules())
        assert match is not None
        assert match.decision == "product"

    def test_keyword_policy_matches(self):
        """包含"赔偿" → policy。"""
        match = apply_rules("赔偿标准是什么", self._rules())
        assert match is not None
        assert match.decision == "policy"

    def test_no_match_returns_none(self):
        """不匹配任何规则 → None（需要 LLM 路由）。"""
        match = apply_rules("帮我看看华为P60和苹果15哪个好", self._rules())
        assert match is None

    def test_thanks_matches_general(self):
        """"谢谢" 匹配问候/感谢规则 → general。"""
        match = apply_rules("谢谢", self._rules())
        assert match is not None
        assert match.decision == "general"

    def test_empty_input_returns_none(self):
        """空输入 → None。"""
        match = apply_rules("", self._rules())
        assert match is None

    def test_whitespace_input_returns_none(self):
        """纯空白输入 → None。"""
        match = apply_rules("   ", self._rules())
        assert match is None

    def test_first_match_wins(self):
        """多个规则匹配时，第一个（优先级最高）的胜出。"""
        rules = self._rules()
        # "订单" 匹配 keyword_order, "政策" 匹配 keyword_policy
        match = apply_rules("订单政策是什么", rules)
        assert match is not None
        # 第一个匹配的规则胜出（keyword_order 在 keyword_policy 前）
        assert match.rule_name == "keyword_order"

    def test_regex_pattern_rules(self):
        """正则可以匹配复杂模式（自定义规则集避免关键词干扰）。"""
        custom_rules = [
            RoutingRule(
                name="regex_test",
                rule_type="regex",
                patterns=[r"退.*货.*政策"],
                decision="policy",
            ),
        ]
        match = apply_rules("你们的退换货政策是什么", custom_rules)
        assert match is not None
        assert match.decision == "policy"

    def test_logistics_match(self):
        """物流关键词匹配 order。"""
        match = apply_rules("我的快递到哪了", self._rules())
        assert match is not None
        assert match.decision == "order"

    def test_cancel_match(self):
        """取消关键词匹配 order。"""
        match = apply_rules("我要取消订单", self._rules())
        assert match is not None
        assert match.decision == "order"

    def test_membership_match(self):
        """会员/等级关键词匹配 product。"""
        match = apply_rules("我的会员等级是多少", self._rules())
        assert match is not None
        assert match.decision == "product"

    def test_return_exchange_match(self):
        """退换货关键词匹配 order。"""
        match = apply_rules("我要退货", self._rules())
        assert match is not None
        assert match.decision == "order"

    def test_price_match(self):
        """价格关键词匹配 product。"""
        match = apply_rules("这个多少钱", self._rules())
        assert match is not None
        assert match.decision == "product"

    def test_custom_rules_override(self):
        """自定义规则可覆盖默认规则。"""
        custom = [
            RoutingRule(
                name="custom_product",
                rule_type="keyword",
                patterns=["自定义商品"],
                decision="product",
            ),
        ]
        # 不匹配默认规则
        assert apply_rules("xyzzy custom query", self._rules()) is None
        # 匹配自定义规则
        match = apply_rules("xyzzy custom query", custom)
        assert match is None  # custom rules don't contain "xyzzy" patterns

        # 用正确的模式测试
        match2 = apply_rules("我要查自定义商品", custom)
        assert match2 is not None
        assert match2.decision == "product"

    def test_match_contains_match_info(self):
        """RoutingMatch 包含匹配信息。"""
        match = apply_rules("查订单", self._rules())
        assert match is not None
        assert match.decision == "order"
        assert match.rule_name == "keyword_order"
        assert match.rule_type == "keyword"
        assert isinstance(match.matched_pattern, str)

    def test_greeting_variants_multiple(self):
        """多个问候变体都能匹配。"""
        greetings = ["嗨", "早上好", "晚上好", "hello", "hi"]
        rules = self._rules()
        for g in greetings:
            match = apply_rules(g, rules)
            assert match is not None, f"'{g}' should match greeting"
            assert match.decision == "general"
