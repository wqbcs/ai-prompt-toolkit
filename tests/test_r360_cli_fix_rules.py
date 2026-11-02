"""R360-N2: CLI_AUTO_FIX_RULES 单一真源钉死（P3-41 声明面语义统一）。

语义模型（机器实测, 2026-11-02）:
  - CLI_AUTO_FIX_RULES(53) = if 链 6 显式 + 追加表 45 + 回落安全子集 2
    = `prompt-cli lint --fix` 默认自动应用集(R359 选项 A 安全护栏收敛)。
  - AUTO_FIXABLE_RULES(198) = Fixer 引擎能力集(LSP Quick Fix/显式修复模式)。
  - 两集非包含关系: 交集 51; CLI 专属 {P026, P029}(引擎未实现, 登记事实);
    引擎专属 147(--fix 不自动应用, R359 宽回落否决留痕)。

增删 if 链/追加表/引擎集 → 本文件计数红 = 强制同步声明面(README/LSP/MCP/
rule_explainer), 防 R359 前"声明 198 实际 51"族漂移回潮。
"""

from __future__ import annotations

from ai_prompt_toolkit.linter.fixer import AUTO_FIXABLE_RULES
from ai_prompt_toolkit.linter.linter import (
    _AUTO_APPEND_FIXES,
    _EXPLICIT_FIX_RULES,
    _SAFE_FALLBACK_RULES,
    CLI_AUTO_FIX_RULES,
    PromptLinter,
)
from ai_prompt_toolkit.types import Finding, Severity


def _finding(rule_id: str) -> Finding:
    return Finding(rule_id=rule_id, severity=Severity.MEDIUM, description="t")


class TestSetComposition:
    def test_counts_pinned(self):
        """集合基数钉死——变更任一来源必红。"""
        assert len(_EXPLICIT_FIX_RULES) == 6
        assert len(_AUTO_APPEND_FIXES) == 45
        assert len(_SAFE_FALLBACK_RULES) == 2
        assert len(CLI_AUTO_FIX_RULES) == 53
        assert len(AUTO_FIXABLE_RULES) == 198

    def test_membership_spot(self):
        """代表性成员/非成员。"""
        for rid in ("P005", "P006", "P016", "P025", "P026", "P029", "P131", "P175", "P258", "P260"):
            assert rid in CLI_AUTO_FIX_RULES, rid
        for rid in ("P001", "P048", "P072", "P080", "P100", "P120"):
            assert rid not in CLI_AUTO_FIX_RULES, rid

    def test_cli_engine_relationship_documented(self):
        """两集关系钉死: 交集 51 / CLI 专属 P026·P029 / 引擎专属 147。

        P026/P029 是 CLI 追加修复, Fixer 引擎未实现——登记事实(非缺陷,
        引擎扩面需 fixer 实现, R360 不抢跑)。若未来引擎补齐, 本测试红=
        强制复核声明面"引擎专属"文案。
        """
        cli = set(CLI_AUTO_FIX_RULES)
        eng = set(AUTO_FIXABLE_RULES)
        assert len(cli & eng) == 51
        assert cli - eng == {"P026", "P029"}
        assert len(eng - cli) == 147


class TestActionConsistency:
    """集合成员与 _get_fix_action 行为一致(无条件修复面全有 action)。"""

    def test_unconditional_rules_have_actions(self):
        """追加表 45 + 无条件显式 3(P025/P026/P029) 任意文本必有 FixAction。"""
        linter = PromptLinter()
        unconditional = set(_AUTO_APPEND_FIXES) | {"P025", "P026", "P029"}
        assert len(unconditional) == 48
        for rid in sorted(unconditional):
            action = linter._get_fix_action(_finding(rid), "任意文本")
            assert action is not None, f"{rid} 应有无条件 FixAction"
            assert action.rule_id == rid

    def test_conditional_rules_gated(self):
        """P005(短文本)/P016(歧义词)/P006(敏感信息) 干净文本无 action=不误修。"""
        linter = PromptLinter()
        clean = "这是一段足够长的正常提示词内容, 不含歧义词也不含敏感信息, 长度超过五十字符以满足条件。" * 2
        assert linter._get_fix_action(_finding("P005"), clean) is None
        assert linter._get_fix_action(_finding("P016"), clean) is None
        assert linter._get_fix_action(_finding("P006"), clean) is None

    def test_safe_fallback_in_engine(self):
        """回落安全子集必须在引擎 198 集内(回落路径 _FIXER._apply_fix 的前提)。"""
        assert set(AUTO_FIXABLE_RULES) >= _SAFE_FALLBACK_RULES


class TestDeclarationSurfaces:
    """声明面统一口径(P3-41): MCP / rule_explainer 与单一真源同集。"""

    def test_mcp_schema_dual_semantics(self):
        from ai_prompt_toolkit.mcp_server import _tool_prompt_lint_json_schema

        out = _tool_prompt_lint_json_schema({})
        assert out["auto_fixable_count"] == 198
        assert out["cli_auto_fix_count"] == 53
        for entry in out["rules"]:
            assert "cli_auto_fix" in entry, entry["rule_id"]
            assert entry["cli_auto_fix"] == (entry["rule_id"] in CLI_AUTO_FIX_RULES)
            assert entry["auto_fixable"] == (entry["rule_id"] in AUTO_FIXABLE_RULES)
            # 语义不变量: cli_fixable ⇒ (引擎可修 ∨ CLI 专属 {P026,P029})
            if entry["cli_auto_fix"]:
                assert entry["auto_fixable"] or entry["rule_id"] in {"P026", "P029"}

    def test_explainer_to_dict_dual_fields(self):
        from ai_prompt_toolkit.linter.rule_explainer import get_all_explanations

        explanations = get_all_explanations(include_metrics=False)
        assert sum(1 for e in explanations if e["cli_fixable"]) == 53
        assert sum(1 for e in explanations if e["auto_fixable"]) == 198

    def test_explainer_meta_three_states(self):
        """三态文案: (--fix) / (Quick Fix/修复引擎) / 否——动态选取各态代表规则。"""
        from ai_prompt_toolkit.linter.rule_explainer import format_explanation_markdown, get_rule_explanation
        from ai_prompt_toolkit.linter.rules import get_all_rules

        cli = set(CLI_AUTO_FIX_RULES)
        eng = set(AUTO_FIXABLE_RULES)
        all_ids = {r.rule_id for r in get_all_rules()}
        cli_rep = sorted(cli & eng & all_ids)[0]
        engine_only = sorted((eng - cli) & all_ids)[0]
        neither = sorted(all_ids - eng - cli)[0]

        meta_cli = format_explanation_markdown(get_rule_explanation(cli_rep)).splitlines()[2]
        assert "可自动修复: ✂ 是(--fix)" in meta_cli, meta_cli
        meta_eng = format_explanation_markdown(get_rule_explanation(engine_only)).splitlines()[2]
        assert "可自动修复: ✂ 是(Quick Fix/修复引擎)" in meta_eng, meta_eng
        meta_no = format_explanation_markdown(get_rule_explanation(neither)).splitlines()[2]
        assert "可自动修复: 否" in meta_no, meta_no
