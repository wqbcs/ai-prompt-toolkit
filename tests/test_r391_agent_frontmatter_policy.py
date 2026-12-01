"""R391 P4-13: skill/subagent frontmatter 策略检查（AGT-201~204）。

调研依据（docs/planning/R391_agentlint_ci与frontmatter策略.md §1）:
- 官方 subagent 字段表: name/description **required**; 完整字段面 camelCase;
  `color`/`experimental` 属 Ignored fields（接受但忽略 → 不得报 typo）;
- 官方 skill 字段表: 字段名"小写+连字符", 唯一例外 `when_to_use`;
- HN 实测（216 skills / 87 subagents）: 57% subagent 未声明 `tools` = 继承全部工具
  （含 Bash）, 69% skill 触发不可靠 —— 分布性缺陷, 适合静态检查。

本文件钉住的契约:
  1. 目标识别: `<hidden>/agents/*.md` = subagent; `docs/agents/*.md`、
     `…/skills/<name>/agents/*.md` **不是**（品类错配 = 恒误报, 同 R269 收窄律）
  2. AGT-201 缺 frontmatter（含未闭合/语法错/顶层非映射, 消息按状态区分）
  3. AGT-202 缺 required 字段（subagent=HIGH（官方 required）/ skill=MEDIUM）
  4. AGT-203 subagent 既无 tools 也无 disallowedTools → MEDIUM
  5. AGT-204 近似拼写 typo（difflib cutoff 0.8, 大小写敏感 → `maxturns` 必被抓）
  6. 指令文件（AGENTS.md/CLAUDE.md）不做 frontmatter 策略检查（品类边界）
  7. TN 钉面: 良性 fixture + 仓内真实 skill 语料 0 条 AGT-2xx
  8. 分级纪律: 全部 ≤ HIGH 且只进 agent-lint, 默认不阻断 `--fail-on high`
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "agent_subagents"
AGENTS_DIR = FIXTURES / ".claude" / "agents"
OK_SUBAGENT = AGENTS_DIR / "reviewer_ok.md"


def _run_cli(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", "ai_prompt_toolkit", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
        timeout=timeout,
        env=env,
    )


def _policy(text: str, target: str = "subagent", name: str = "x.md"):
    from ai_prompt_toolkit.security.agent_config_scanner import check_frontmatter_policy

    return check_frontmatter_policy(name, text, target=target)


# ─────────────────────────────────────────────────────── 目标识别


class TestSubagentTargetDetection:
    @pytest.mark.parametrize(
        "path,expected",
        [
            (Path(".claude/agents/reviewer.md"), "subagent"),
            (Path(".codeartsdoer/agents/reviewer.md"), "subagent"),
            (Path("sub/.claude/agents/deep.md"), "subagent"),
            # 品类边界: 非隐藏目录 / skill 内部自带 agents 目录 → 不是 subagent
            (Path("docs/agents/plain.md"), None),
            (Path(".agents/skills/demo/agents/nested.md"), None),
            (Path(".claude/agents/README.txt"), None),
        ],
    )
    def test_detect(self, path: Path, expected: str | None) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import detect_agent_target

        assert detect_agent_target(path) == expected

    def test_discovery_skips_decoy_directories(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files

        found = {p.relative_to(ROOT).as_posix(): t for p, t in discover_agent_files(FIXTURES)}
        assert "tests/fixtures/agent_subagents/docs/agents/plain_doc.md" not in found
        assert "tests/fixtures/agent_subagents/.agents/skills/demo/agents/nested_note.md" not in found
        assert found["tests/fixtures/agent_subagents/.claude/agents/reviewer_ok.md"] == "subagent"
        assert len(found) == 5  # 5 个 subagent fixture, 2 个诱饵不入


# ─────────────────────────────────────────────────────── AGT-201


class TestAGT201MissingFrontmatter:
    def test_missing_frontmatter_reported(self) -> None:
        findings = _policy("# just a body\n", target="subagent")
        assert [f.rule_id for f in findings] == ["AGT-201"]
        assert "缺少 frontmatter" in findings[0].description
        assert findings[0].details["fm_state"] == "missing"

    @pytest.mark.parametrize(
        "text,state",
        [
            ("---\nname: x\n", "unclosed"),
            ("---\nname: [unclosed\n---\nbody\n", "invalid"),
            ("---\n- a\n- b\n---\nbody\n", "not_mapping"),
        ],
    )
    def test_malformed_frontmatter_states(self, text: str, state: str) -> None:
        findings = _policy(text, target="skill")
        assert [f.rule_id for f in findings] == ["AGT-201"]
        assert findings[0].details["fm_state"] == state

    def test_instruction_files_exempt(self) -> None:
        assert _policy("# AGENTS.md 本来就没有 frontmatter\n", target="instruction") == []


# ─────────────────────────────────────────────────────── AGT-202


class TestAGT202RequiredFields:
    def test_subagent_missing_both_is_high(self) -> None:
        findings = _policy("---\ntools: Read\n---\nbody\n", target="subagent")
        ids = [f.rule_id for f in findings]
        assert ids.count("AGT-202") == 2
        assert all(f.severity.value == "high" for f in findings if f.rule_id == "AGT-202")
        assert {f.details["missing_key"] for f in findings if f.rule_id == "AGT-202"} == {"name", "description"}

    def test_skill_missing_description_is_medium(self) -> None:
        findings = _policy("---\nname: x\n---\nbody\n", target="skill")
        sev = [(f.rule_id, f.severity.value) for f in findings]
        assert sev == [("AGT-202", "medium")]
        assert findings[0].details["missing_key"] == "description"

    def test_name_not_required_for_skill(self) -> None:
        # skill 的 name 缺省由目录名补齐 → 只报 description
        findings = _policy("---\ndescription: does things\n---\nbody\n", target="skill")
        assert findings == []


# ─────────────────────────────────────────────────────── AGT-203


class TestAGT203ToolSurface:
    def test_no_tools_reported(self) -> None:
        findings = _policy("---\nname: n\ndescription: d\n---\nbody\n", target="subagent")
        assert [f.rule_id for f in findings] == ["AGT-203"]
        assert findings[0].severity.value == "medium"

    @pytest.mark.parametrize("key", ["tools", "disallowedTools"])
    def test_either_declaration_satisfies(self, key: str) -> None:
        findings = _policy(f"---\nname: n\ndescription: d\n{key}: Read\n---\nbody\n", target="subagent")
        assert findings == []


# ─────────────────────────────────────────────────────── AGT-204


class TestAGT204TypoKeys:
    def test_case_typo_caught(self) -> None:
        # maxturns vs maxTurns 是官方方言错拼的典型形态（大小写敏感 → 必须抓）
        findings = _policy("---\nname: n\ndescription: d\ntools: Read\nmaxturns: 3\n---\nbody\n", target="subagent")
        assert [f.rule_id for f in findings] == ["AGT-204"]
        assert findings[0].details["suggest"] == "maxTurns"
        assert findings[0].severity.value == "low"

    def test_ignored_fields_and_extensions_are_legal(self) -> None:
        # color/experimental = 官方 Ignored fields; metadata/allowed-tools/license
        # = 本仓真实 skill 语料在用 → 一律不得报 typo
        legal = (
            "---\nname: n\ndescription: d\ntools: Read\ncolor: blue\nexperimental: true\n"
            "metadata:\n  version: 1\nallowed-tools: Read\nlicense: MIT\n---\nbody\n"
        )
        assert _policy(legal, target="subagent") == []

    def test_unknown_but_far_key_not_reported(self) -> None:
        # 全字段白名单被否（多方言必误报）—— 只有"近似拼写"才报
        findings = _policy(
            "---\nname: n\ndescription: d\ntools: Read\nx_custom_vendor_field: 1\n---\nbody\n",
            target="subagent",
        )
        assert findings == []


# ─────────────────────────────────────────────────────── 分级/落点纪律


class TestSeverityDiscipline:
    def test_no_policy_finding_above_high(self) -> None:
        findings = _policy("body without frontmatter\n", target="subagent")
        assert all(f.severity.value in ("low", "medium", "high") for f in findings)


# ─────────────────────────────────────────────────────── TN 钉面


class TestTNCorpus:
    def test_benign_subagent_fixture_clean(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        assert [f.to_dict() for f in scan_agent_target(OK_SUBAGENT)] == []

    @pytest.mark.parametrize("root", [".agents", ".atomcode", ".claude/skills"])
    def test_repo_own_skills_have_no_policy_findings(self, root: str) -> None:
        # 自证语料（R334 同款）: 本仓真实 skill 文件（含 license/metadata/
        # allowed-tools/disable-model-invocation 等生态扩展键）不得产生 AGT-2xx
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files, scan_agent_targets

        files = discover_agent_files(ROOT / root)
        assert files, f"{root} 未被发现 = 语料钉面失效"
        reports = scan_agent_targets(files)
        policy = [
            (r["path"], f["rule_id"]) for r in reports for f in r["findings"] if str(f["rule_id"]).startswith("AGT-")
        ]
        assert policy == [], f"{root} 出现 frontmatter 策略误报: {policy}"

    def test_policy_findings_do_not_block_fail_on_high_on_clean_subagent(self) -> None:
        # 分级纪律: 策略检查是"建议"级 —— 干净 subagent 在 --fail-on high 下 rc0
        cp = _run_cli(["agent-lint", "-t", str(OK_SUBAGENT), "--fail-on", "high"])
        assert cp.returncode == 0, cp.stdout + cp.stderr
        assert "PASS" in cp.stdout
