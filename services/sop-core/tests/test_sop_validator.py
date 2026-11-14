"""规则 6 静态预检（可解析 + 变量闭包）回归测试。

背景：规则 6 原版只查 expression 非空；「非空但一执行必炸」的公式
（括号不闭合、危险关键字、裸引用未声明变量）会放行到运行时才报
「表达式语法错误 / 表达式包含未知量」，白烧评测预算（Wren dry-plan 对照结论）。
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

SOP_CORE_SRC = Path(__file__).resolve().parents[1] / "src"
ENGTOOLS_SRC = Path(__file__).resolve().parents[2] / "engtools" / "src"
for _p in (str(ENGTOOLS_SRC), str(SOP_CORE_SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sop_core.sop_validator import validate_sop_data


def _calc_sop(expression=None, expressions=None, variables=None,
              extra_steps=(), blackboard=None):
    """构造一条除 calculator 表达式外全部合规的最小 SOP。"""
    inputs = {}
    if expression is not None:
        inputs["expression"] = expression
    if expressions is not None:
        inputs["expressions"] = expressions
    if variables is not None:
        inputs["variables"] = variables
    steps = list(extra_steps) + [{
        "id": "calc_1",
        "description": {"content": "计算", "citations": []},
        "tool": "calculator",
        "inputs": inputs,
        "outputs": {"result": "."},
        "analysis_status": "analyzed",
    }]
    return {"id": "t", "steps": steps, "blackboard": blackboard}


def _producer_step(*keys):
    """上游产出步骤：outputs 含 keys（供变量闭包用）。"""
    return {
        "id": f"prod_{'_'.join(keys)}",
        "description": {"content": "产出变量", "citations": []},
        "tool": "echo",
        "inputs": {"text": "x"},
        "outputs": {k: "." for k in keys},
        "analysis_status": "analyzed",
    }


class CalculatorStaticPreflightTests(unittest.TestCase):
    """引擎可用时：不可解析/未声明变量的公式在发布闸被拦。"""

    def test_unbalanced_parenthesis_rejected(self):
        problems = validate_sop_data(_calc_sop(expression="sqrt(12+"))
        self.assertTrue(any("不可解析" in p for p in problems), problems)

    def test_dangerous_keyword_rejected(self):
        problems = validate_sop_data(_calc_sop(expression="os.system(1)"))
        self.assertTrue(any("不允许" in p for p in problems), problems)

    def test_bare_undeclared_variable_rejected(self):
        problems = validate_sop_data(_calc_sop(expression="T + Z0"))
        self.assertTrue(any("未声明" in p and "T" in p for p in problems), problems)

    def test_upstream_produced_variable_accepted(self):
        sop = _calc_sop(
            expression="T + Z0",
            extra_steps=[_producer_step("T", "Z0")],
        )
        self.assertEqual(validate_sop_data(sop), [])

    def test_variables_dict_supplies_symbol(self):
        sop = _calc_sop(expression="W * 2", variables={"W": "${风速}"})
        self.assertEqual(validate_sop_data(sop), [])

    def test_equation_skips_closure(self):
        # 方程求解路径允许未知量（solve_for 语义），只查可解析
        sop = _calc_sop(expression="x + 2 = 5")
        self.assertEqual(validate_sop_data(sop), [])

    def test_placeholder_resolved_by_upstream(self):
        sop = _calc_sop(
            expression="${水位} * 2",
            extra_steps=[_producer_step("水位")],
        )
        self.assertEqual(validate_sop_data(sop), [])

    def test_placeholder_missing_when_required_declared(self):
        # required 已声明「水位」且被别处引用（规则 4 合规），
        # 但本步引用的 ${洪水位} 既非入参也无产出 → 深检必须点名
        referrer = {
            "id": "ref_1",
            "description": {"content": "引用入参", "citations": []},
            "tool": "echo",
            "inputs": {"text": "${水位}"},
            "outputs": {"echoed": "."},
            "analysis_status": "analyzed",
        }
        sop = _calc_sop(
            expression="${洪水位} * 2",
            extra_steps=[referrer],
            blackboard={"required": ["水位"]},
        )
        self.assertTrue(
            any("洪水位" in p for p in validate_sop_data(sop)),
            validate_sop_data(sop),
        )

    def test_placeholder_ok_when_required_declared(self):
        sop = _calc_sop(
            expression="${水位} * 2",
            blackboard={"required": ["水位"]},
        )
        self.assertEqual(validate_sop_data(sop), [])

    def test_batch_item_unparseable_rejected(self):
        sop = _calc_sop(expressions=["1 + 1", "(((", "2 * 3"])
        problems = validate_sop_data(sop)
        self.assertTrue(any("不可解析" in p for p in problems), problems)

    def test_batch_empty_item_rejected(self):
        sop = _calc_sop(expressions=["1 + 1", "  "])
        problems = validate_sop_data(sop)
        self.assertTrue(any("为空" in p for p in problems), problems)

    def test_cjk_bare_identifier_rejected(self):
        # 中文裸名运行时不会被 ${} 替换，必报未知量——静态就该拦
        problems = validate_sop_data(_calc_sop(expression="设计高水位 + 设计低水位"))
        self.assertTrue(any("未声明" in p for p in problems), problems)

    def test_pure_numeric_expression_accepted(self):
        self.assertEqual(validate_sop_data(_calc_sop(expression="sqrt(12+4)")), [])

    def test_non_calculator_step_untouched(self):
        sop = {
            "id": "t",
            "steps": [{
                "id": "s1",
                "description": {"content": "检索", "citations": []},
                "tool": "knowledge_search",
                "inputs": {"query": "${问题} 规范"},
                "outputs": {"r": "."},
                "analysis_status": "analyzed",
            }],
        }
        self.assertEqual(validate_sop_data(sop), [])


class CalculatorPreflightDegradationTests(unittest.TestCase):
    """engtools/sympy 缺失（sop-core 独立装）时深检整体跳过，规则 6 非空仍在。"""

    def test_deep_check_skipped_without_engine(self):
        with mock.patch("sop_core.sop_validator._ENGINE_PRECHECK", False):
            problems = validate_sop_data(_calc_sop(expression="sqrt(12+"))
        self.assertEqual(problems, [])

    def test_rule6_nonempty_survives_degradation(self):
        with mock.patch("sop_core.sop_validator._ENGINE_PRECHECK", False):
            problems = validate_sop_data(_calc_sop(expression="  "))
        self.assertTrue(any("缺少 expression" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
