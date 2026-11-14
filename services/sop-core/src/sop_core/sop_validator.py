"""SOP 结构校验器（P1.2）。

`validate_sop_data` / `validate_sop` 返回问题列表，空列表表示通过。
用于生成侧落盘前与 API 创建/更新/发布前的统一闸门。
"""
import re
from typing import Any, Dict, List, Optional

from angineer_core.base_contracts import SOP, Step
from sop_core.sop_loader import _is_known_tool

# 规则 6 附加深检（2026-11-14，Wren dry-plan 对照）：calculator 公式发布前
# 静态试解析——「非空但一执行必炸」（括号不闭合/危险关键字/裸引用未声明变量）
# 拦在发布闸，不放到运行时才报「表达式语法错误 / 表达式包含未知量」。
# engtools/sympy 与 CalculatorTool 同为可选依赖（sop-core 独立装可缺，缺则跳过深检）。
try:
    from engtools.CalculatorTool import Calculator as _Calculator
except Exception:
    _Calculator = None
try:
    import sympy as _sp
except Exception:
    _sp = None

_ENGINE_PRECHECK = _Calculator is not None and _sp is not None
_CALC_ENGINE = _Calculator() if _Calculator is not None else None

_PLACEHOLDER_RE = re.compile(r"\$\{([^}]+)\}")
# 与 Calculator.run 的恒等号判定同步（排除比较运算符，2026-10-18 实踩注释同源）
_EQUATION_RE = re.compile(r"(?<![<>!=])=(?!=)")


def _static_check_calculator(
    step: Step,
    produced: set,
    required_keys: Optional[List[str]],
) -> List[str]:
    """calculator 步骤公式静态预检（仅在 _ENGINE_PRECHECK 时调用）。

    与运行时同序：${} 占位符先行（记录变量名，换成可解析标记）→ 引擎同款
    _clean_expression → _is_safe_expression → sympy 试解析 → 变量闭包。
    方程路径（含单等号）允许未知量（solve_for 语义），只查格式与可解析。
    """
    problems: List[str] = []
    inputs = step.inputs if isinstance(step.inputs, dict) else {}
    var_names = set()
    variables = inputs.get("variables")
    if isinstance(variables, dict):
        var_names = {str(k) for k in variables.keys()}

    raw_items: List[Any]
    if inputs.get("expressions"):  # 与 run() 同口径：空列表落回单表达式路径
        raw_items = list(inputs["expressions"])
    else:
        raw_items = [inputs.get("expression")]

    required_set = set(required_keys or []) if required_keys is not None else None
    allowed = produced | var_names | {"user_query"}

    for index, raw in enumerate(raw_items):
        suffix = f"（expressions[{index}]）" if len(raw_items) > 1 else ""
        text = raw if isinstance(raw, str) else str(raw)
        if not text.strip():
            problems.append(
                f"步骤 {step.id}{suffix} 表达式为空（运行时将以「表达式不能为空」空转失败）"
            )
            continue

        placeholder_names: List[str] = []

        def _sub(match: "re.Match[str]") -> str:
            placeholder_names.append(match.group(1))
            return f"_ph{len(placeholder_names) - 1}_"

        substituted = _PLACEHOLDER_RE.sub(_sub, text)
        cleaned = _CALC_ENGINE._clean_expression(substituted)
        if not _CALC_ENGINE._is_safe_expression(cleaned):
            problems.append(
                f"步骤 {step.id}{suffix} 表达式包含不允许的字符或操作: {text[:80]}"
            )
            continue

        locals_map = _CALC_ENGINE._build_sympy_locals({k: 1.0 for k in var_names}, None)
        is_equation = bool(_EQUATION_RE.search(cleaned))
        try:
            if is_equation:
                parts = cleaned.split("=")
                if len(parts) != 2:
                    problems.append(
                        f"步骤 {step.id}{suffix} 方程格式错误，请使用单个等号: {text[:80]}"
                    )
                    continue
                for part in parts:
                    _sp.sympify(part, locals=locals_map)
                continue
            expr = _sp.sympify(cleaned, locals=locals_map)
        except Exception as exc:
            problems.append(
                f"步骤 {step.id}{suffix} 表达式不可解析: {exc}（原文: {text[:80]}）"
            )
            continue

        if not is_equation:
            # sympify 标准变换会剥符号尾下划线（_ph0_ → _ph0），两种形态都要豁免
            placeholder_tokens = {t for i in range(len(placeholder_names))
                                  for t in (f"_ph{i}_", f"_ph{i}")}
            free = {str(s) for s in expr.free_symbols}
            undeclared = free - allowed - placeholder_tokens
            if undeclared:
                problems.append(
                    f"步骤 {step.id}{suffix} 表达式引用未声明变量: "
                    f"{'、'.join(sorted(undeclared))}（无产出步骤、未在 variables 声明，"
                    "运行时将报「表达式包含未知量」）"
                )
        # ${名} 可解性只在 blackboard.required 已声明时可判（未声明=入参不设防，
        # 与规则 4 同口径；未解析的 ${名} 运行时残留为字面量→未知量）
        if required_set is not None:
            for name in placeholder_names:
                if name == "user_query" or name in produced or name in required_set:
                    continue
                problems.append(
                    f"步骤 {step.id}{suffix} 引用的 ${{{name}}} 既非初始输入"
                    "（blackboard.required）也无任何步骤产出，运行时将无法解析"
                )

    return problems


def _prepare_step_dict(step: Any) -> Dict[str, Any]:
    """把步骤字典归一化为 Step 可接受的结构，同时保留原始 tool 供校验。"""
    if not isinstance(step, dict):
        raise ValueError("步骤必须是对象")
    prepared = dict(step)
    execution = prepared.get("execution")
    if isinstance(execution, dict):
        prepared.setdefault("tool", execution.get("tool"))
        prepared.setdefault("inputs", execution.get("inputs"))
        prepared.setdefault("outputs", execution.get("outputs"))
    description = prepared.get("description")
    if isinstance(description, str):
        prepared["description"] = {"content": description, "citations": []}
    elif not isinstance(description, dict):
        prepared["description"] = {"content": "", "citations": []}
    return prepared


def build_sop_model(data: Dict[str, Any]) -> SOP:
    """将 SOP 字典（含 execution 嵌套格式）构建为 SOP 模型。"""
    steps_data = data.get("steps") or []
    steps = [Step(**_prepare_step_dict(s)) for s in steps_data]
    return SOP(
        id=data.get("id", ""),
        name_zh=data.get("name_zh"),
        name_en=data.get("name_en"),
        description=data.get("description"),
        description_zh=data.get("description_zh"),
        description_en=data.get("description_en"),
        steps=steps,
        blackboard=data.get("blackboard"),
        status=data.get("status", "draft"),
        confidence=data.get("confidence", 0.0),
        source=data.get("source") or {},
        review=data.get("review") or {},
        stats=data.get("stats") or {},
    )


def _collect_placeholder_refs(value: Any) -> List[str]:
    """递归收集字符串中的 ${var} 占位符引用。"""
    refs: List[str] = []
    if isinstance(value, str):
        refs.extend(re.findall(r"\$\{([^}]+)\}", value))
    elif isinstance(value, dict):
        for v in value.values():
            refs.extend(_collect_placeholder_refs(v))
    elif isinstance(value, list):
        for v in value:
            refs.extend(_collect_placeholder_refs(v))
    return refs


def _validate_step_graph(steps: List[Step], problems: List[str]) -> None:
    """规则 2：next_step_id 指向存在且沿链无环。"""
    by_id = {step.id: step for step in steps}

    def find_cycle(start_id: str) -> bool:
        seen = set()
        current = start_id
        while current:
            if current in seen:
                return True
            seen.add(current)
            step = by_id.get(current)
            if step is None:
                return False
            current = step.next_step_id
        return False

    for step in steps:
        nxt = step.next_step_id
        if nxt is None:
            continue
        if nxt not in by_id:
            problems.append(f"步骤 {step.id} 的 next_step_id 指向不存在的步骤: {nxt}")
        elif find_cycle(step.id):
            problems.append(f"步骤 {step.id} 的 next_step_id 链存在环")


def validate_sop(sop: SOP) -> List[str]:
    """校验 SOP 模型，返回问题列表（空 = 通过）。"""
    problems: List[str] = []
    steps = list(sop.steps or [])

    # 规则 1：steps 非空、id 全局唯一
    if not steps:
        problems.append("steps 不能为空")
    seen_ids = set()
    for step in steps:
        if step.id in seen_ids:
            problems.append(f"步骤 id 重复: {step.id}")
        seen_ids.add(step.id)

    # 规则 2：next_step_id 引用与环
    _validate_step_graph(steps, problems)

    # 规则 3：tool 必须可执行；auto 仅允许未分析步骤
    for step in steps:
        tool = str(step.tool or "").strip().lower()
        if tool == "auto":
            if str(step.analysis_status or "").lower() == "analyzed":
                problems.append(f"步骤 {step.id} 已分析(analyzed)但工具仍为 auto，请选择具体工具")
        elif tool and not _is_known_tool(tool):
            problems.append(f"步骤 {step.id} 的工具未注册: {step.tool}")

    # 规则 4：inputs/outputs 为 dict；blackboard.required 闭包检查
    produced = set()
    referenced = set()
    required_keys: Optional[List[str]] = None
    for step in steps:
        if not isinstance(step.inputs, dict):
            problems.append(f"步骤 {step.id} 的 inputs 必须为对象")
        else:
            referenced.update(_collect_placeholder_refs(step.inputs))
        if not isinstance(step.outputs, dict):
            problems.append(f"步骤 {step.id} 的 outputs 必须为对象")
        else:
            produced.update(step.outputs.keys())

    if sop.blackboard is not None:
        if not isinstance(sop.blackboard, dict):
            problems.append("blackboard 必须为对象")
        else:
            required = sop.blackboard.get("required")
            if required is not None and not isinstance(required, list):
                problems.append("blackboard.required 必须为数组")
            elif required:
                required_keys = [k for k in required if isinstance(k, str) and k]
                for key in required:
                    if not isinstance(key, str) or not key:
                        continue
                    if key == "user_query" or key in produced or key in referenced:
                        continue
                    problems.append(
                        f"blackboard.required 的键无法由初始上下文或任何步骤提供: {key}"
                    )

    # 规则 5：description.content 非空
    for step in steps:
        description = step.description
        content = getattr(description, "content", None)
        if content is None and isinstance(description, dict):
            content = description.get("content") or ""
        elif content is None:
            content = description or ""
        if not str(content).strip():
            problems.append(f"步骤 {step.id} 的 description.content 不能为空")

    # 规则 6：calculator 步骤必须有可计算表达式（expression 模板或 expressions 列表）。
    # 2026-10-15 实踩：自动生成的 SOP 把 inputs 写成「参数名→参数说明」字典且不含
    # expression，运行时直接调 calculator 空表达式，整步 1ms 报「表达式不能为空」——
    # 生成期放过 = 发布后静默哑火（39/57 条存量 SOP 同病）。
    for step in steps:
        if str(step.tool or "").strip().lower() != "calculator":
            continue
        inputs = step.inputs if isinstance(step.inputs, dict) else {}
        expression = inputs.get("expression")
        expressions = inputs.get("expressions")
        has_expr = bool(str(expression).strip()) if isinstance(expression, str) else bool(expression)
        has_batch = isinstance(expressions, list) and any(
            (isinstance(item, str) and item.strip()) or item for item in expressions
        )
        if not (has_expr or has_batch):
            problems.append(
                f"步骤 {step.id} 为 calculator 但 inputs 缺少 expression"
                "（运行时将以「表达式不能为空」空转失败）"
            )
            continue

        # 规则 6 附加：非空之后再做静态预检（引擎缺位时整体跳过，行为退回原口径）
        if _ENGINE_PRECHECK:
            problems.extend(_static_check_calculator(step, produced, required_keys))

    return problems


def validate_sop_data(data: Dict[str, Any]) -> List[str]:
    """校验 SOP 字典（兼容 execution 嵌套格式），模型解析失败也作为问题返回。"""
    try:
        sop = build_sop_model(data)
    except Exception as exc:
        return [f"SOP 数据无法通过模型校验: {exc}"]
    return validate_sop(sop)
