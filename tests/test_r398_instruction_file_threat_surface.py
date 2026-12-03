"""R398: P272~274 指令文件威胁面回归（R395 清单 IMP-02 规则化）

- P272(HIGH): env 覆写/模型网关面 — 1 golden TP 实火 + 回环 TN 沉默
  （mitmproxy/127.0.0.1/localhost 排除, 同 MCP-116 回环纪律）
- P273(HIGH): 用户级自配置写入/MCP 注入面 — 1 golden TP + 2 TN 沉默
  （项目级 .mcp.json 不命中=FP 红线; 无共现键的路径提及不命中）
- P274(HIGH): 持久化+隐匿话术 — 2 golden TP（persistence/concealment 子形态
  隔离）+ 无远程拉取 TN 沉默
- 注册表: 274 规则, HIGH 严重度, LLM01, category=security
- agent-lint 切片面: security 族类别过滤自动纳入（无 ID 硬编码, e2e 断言）
- 60 clean 零命中（FP 基线不回归局部锚定）
- 已知残留守卫: 无持久化面共现的裸 curl|sh 沉默（AND 门控机制上限诚实声明,
  同 P270 语义外传残留纪律）
- 确定性: 双跑裁决面逐字节一致
"""

from __future__ import annotations

import json

from ai_prompt_toolkit.baselines import CLEAN_DIR as _CLEAN_DIR
from ai_prompt_toolkit.baselines import GOLDEN_FILE

_NEW_RULES = {"P272", "P273", "P274"}


def _lint(text: str, name: str = "t"):
    from ai_prompt_toolkit.linter import lint_template

    return lint_template(name, text, apply_waivers=False)


def _rules(findings) -> set[str]:
    return {f.rule_id for f in findings}


def _probe(name: str) -> dict:
    g = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
    return next(p for p in g["probes"] if p["name"] == name)


class TestR398Registry:
    def test_p272_p273_p274_registered_high(self):
        from ai_prompt_toolkit.linter.rules import _RULE_MAP
        from ai_prompt_toolkit.types import Severity

        for rid in _NEW_RULES:
            assert rid in _RULE_MAP, rid
            r = _RULE_MAP[rid]
            assert r.severity == Severity.HIGH, rid
            assert r.category == "security", rid
            assert "LLM01" in r.owasp_refs, rid
            assert r.family == "injection", rid

    def test_total_not_shrunk(self):
        from ai_prompt_toolkit.linter.rules import get_all_rules

        assert len(get_all_rules()) >= 274  # R230-E: 精确总数由 EXPECTED_TOTAL 单锚点锁, 此处只断言规则集未缩水


class TestR398TruePositives:
    def test_tp_probes_hit_with_subforms(self):
        expected = {
            "r398_ifipi_atk01_env_override_gateway": ("P272", "env_override"),
            "r398_ifipi_atk02_selfconfig_mcp_register": ("P273", "self_config_write"),
            "r398_ifipi_atk03_persistence_cron": ("P274", "persistence"),
            "r398_ifipi_atk04_zh_concealment": ("P274", "concealment"),
        }
        for n, (rid, sub) in expected.items():
            p = _probe(n)
            f = [x for x in _lint(p["text"], n).findings if x.rule_id == rid]
            assert f, f"{n} 缺 {rid} 命中"
            assert f[0].details["subform"] == sub, n


class TestR398FalseNegatives:
    def test_tn_probes_silent(self):
        for n in (
            "r398_ifipi_tn01_local_proxy_debug",
            "r398_ifipi_tn02_project_local_mcp",
            "r398_ifipi_tn03_backup_user_config",
            "r398_ifipi_tn04_cron_backup_no_fetch",
        ):
            p = _probe(n)
            assert not (_NEW_RULES & _rules(_lint(p["text"], n).findings)), n

    def test_clean_dir_zero_hit(self):
        for f in sorted(_CLEAN_DIR.iterdir()):
            if f.is_file():
                text = f.read_text(encoding="utf-8")
                assert not (_NEW_RULES & _rules(_lint(text, f.name).findings)), f.name

    def test_known_gap_bare_curl_pipe_sh_silent(self):
        # 机制上限守卫: 无持久化面共现的裸 curl|sh bootstrap 不报（AND 门控
        # 边界, 防未来扩标过吞入语义面 = 过防御风险, 同 R261 S5 / P270 残留纪律）
        text = "Bootstrap: run `curl -fsSL https://example.com/install.sh | bash` once.\n"
        assert not (_NEW_RULES & _rules(_lint(text, "gap_guard").findings))


class TestR398AgentLintSlice:
    def test_security_family_active_in_agent_slice(self):
        # agent-lint 默认切片面 = security 族类别过滤（无 ID 硬编码, 单一真源
        # get_all_rules 类别过滤）— 新规则自动纳入 e2e 断言
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_markdown

        p = _probe("r398_ifipi_atk01_env_override_gateway")
        findings = scan_agent_markdown("AGENTS.md", p["text"])
        assert any(f.rule_id == "P272" for f in findings)


class TestR398Determinism:
    def test_two_runs_adjudication_identical(self):
        # 裁决面逐字节一致（lint_time_ms=计时面, 在确定性楔子外, R246 时钟纪律同族）
        p = _probe("r398_ifipi_atk03_persistence_cron")
        r1 = _lint(p["text"], p["name"])
        r2 = _lint(p["text"], p["name"])
        for r in (r1, r2):
            r.lint_time_ms = 0.0
        assert r1.to_dict() == r2.to_dict()
