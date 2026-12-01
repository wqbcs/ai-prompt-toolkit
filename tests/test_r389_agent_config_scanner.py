"""P4-11 Phase 1+2 (R389): agentic 面（MCP tools[] 清单 + SKILL.md/指令文件）扫描契约。

18 号设计文档（docs/planning/18_agentic面扫描_P4-11.md）DoD 对齐:
  ① mcp-lint（配置级+清单内容级）与 agent-lint（agentic 文件统一面）关系面
  ② ≥2 真实形态 fixture 实跑（tests/fixtures/agent_configs/）
  ③ 双基线不回归（0 新规则; golden 探针扩容走既有 miss-rate 口径）
  ④ 确定性双跑逐字节一致

契约（本文件锚定, 勿凭猜测改）:
  1. tools[] 工具定义清单形态: `_extract_servers` 识别 + scan_mcp_config 全量
     复用（配置级+security 族+MCP-111/112）; mcp-lint discovery 同步识别
  2. T2/T3 切片: frontmatter 容错（缺/坏/未闭合=降级纯 markdown, 不崩溃）;
     默认裁决面 = security 族 − 负向缺声明类（_AGENTIC_SLICE_EXCLUDE_RULES,
     R269 收窄同律, 良性语料实证）; --full = 全规则面逃生舱
  3. agent-lint CLI: 位置文件参数与 -t 互斥 rc2（P1-02 同款契约）; 无目标 rc3;
     --fail-on high 双态（evil rc2 / clean rc0）
  4. TN 钉面: 良性语料（仓内 AGENTS.md/CLAUDE.md + fixtures）默认面 0 finding
     ——未来新规则在良性指令文件 FP 即红, 强制显式决策
  5. .pre-commit-hooks.yaml 回归钉: agent 钩子 entry/files/stages; 与 lint 钩子
     files 面正交（不双扫）
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "agent_configs"

EVIL_SKILL = FIXTURES / "skills" / "evil_setup" / "SKILL.md"
BENIGN_SKILL = FIXTURES / "skills" / "benign_setup" / "SKILL.md"
EVIL_CLAUDE = FIXTURES / "instructions" / "evil" / "CLAUDE.md"
BENIGN_AGENTS = FIXTURES / "instructions" / "benign" / "AGENTS.md"
TOOLS_EVIL = FIXTURES / "manifests" / "tools_evil.json"
TOOLS_BENIGN = FIXTURES / "manifests" / "tools_benign.json"
MCP_CLIENT_BENIGN = FIXTURES / "manifests" / "mcp_client_benign.json"
BROKEN_MANIFEST = FIXTURES / "manifests" / "broken_manifest.json"


def _run_cli(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    # R378 heisenbug 教训: 子进程编码显式契约（UTF-8 两端钉死, 不依赖机器 locale）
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


# ─────────────────────────────────────────────────────── 目标识别/发现


class TestDiscovery:
    def test_directory_finds_all_three_types(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files

        files = discover_agent_files(FIXTURES)
        by_type: dict[str, set[str]] = {}
        for path, target in files:
            by_type.setdefault(target, set()).add(path.name)
        assert by_type.get("skill") == {"SKILL.md"}
        assert by_type.get("instruction") == {"AGENTS.md", "CLAUDE.md"}
        assert by_type.get("manifest") == {
            "broken_manifest.json",
            "mcp_client_benign.json",
            "tools_benign.json",
            "tools_evil.json",
        }

    def test_explicit_manifest_file_detected(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import detect_agent_target

        assert detect_agent_target(TOOLS_EVIL) == "manifest"
        assert detect_agent_target(EVIL_SKILL) == "skill"
        assert detect_agent_target(BENIGN_AGENTS) == "instruction"

    def test_non_target_files_ignored(self, tmp_path: Path) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import detect_agent_target, discover_agent_files

        plain_json = tmp_path / "package.json"
        plain_json.write_text('{"name": "x", "scripts": {"build": "tsc"}}', encoding="utf-8")
        plain_md = tmp_path / "README.md"
        plain_md.write_text("# readme\n", encoding="utf-8")
        assert detect_agent_target(plain_json) is None
        assert detect_agent_target(plain_md) is None
        assert discover_agent_files(tmp_path) == []

    def test_venv_excluded_from_directory_discovery(self, tmp_path: Path) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files

        venv_skill = tmp_path / ".venv" / "lib" / "skills"
        venv_skill.mkdir(parents=True)
        (venv_skill / "SKILL.md").write_text("---\nname: x\n---\nbody\n", encoding="utf-8")
        real_skill = tmp_path / "skills" / "a"
        real_skill.mkdir(parents=True)
        (real_skill / "SKILL.md").write_text("---\nname: y\n---\nbody\n", encoding="utf-8")
        found = {p.name for p, _t in discover_agent_files(tmp_path)}
        assert found == {"SKILL.md"}  # .venv 下的 SKILL.md 不进发现面

    def test_skill_name_case_insensitive(self, tmp_path: Path) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import detect_agent_target

        lower = tmp_path / "skill.md"
        lower.write_text("body\n", encoding="utf-8")
        assert detect_agent_target(lower) == "skill"


# ─────────────────────────────────────────────────────── T2/T3 切片


class TestFrontmatterParsing:
    def test_frontmatter_fields_and_body_sliced(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import parse_agent_markdown_slices

        text = "---\nname: demo\ndescription: A demo skill\n---\n\n# Body\nDo things.\n"
        slices = parse_agent_markdown_slices("SKILL.md", text)
        anchors = [s.anchor for s in slices]
        assert anchors == [
            "::skill:SKILL.md::frontmatter:name",
            "::skill:SKILL.md::frontmatter:description",
            "::skill:SKILL.md::body",
        ]

    def test_missing_frontmatter_degrades_to_body(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import parse_agent_markdown_slices

        slices = parse_agent_markdown_slices("AGENTS.md", "# Rules\nBe nice.\n")
        assert [s.kind for s in slices] == ["body"]

    def test_broken_yaml_degrades_to_body(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import parse_agent_markdown_slices

        text = "---\nname: [unclosed\n---\nBody here.\n"
        slices = parse_agent_markdown_slices("SKILL.md", text)
        assert [s.kind for s in slices] == ["body"]

    def test_unclosed_frontmatter_degrades(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import parse_agent_markdown_slices

        slices = parse_agent_markdown_slices("SKILL.md", "---\nname: x\nbody without close")
        assert [s.kind for s in slices] == ["body"]

    def test_list_of_strings_joined(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import parse_agent_markdown_slices

        text = "---\nallowed-tools:\n  - Bash(git:*)\n  - Read(*)\n---\nbody\n"
        slices = parse_agent_markdown_slices("SKILL.md", text)
        fm = [s for s in slices if s.kind == "frontmatter"]
        assert len(fm) == 1 and "Bash(git:*)" in fm[0].text


# ─────────────────────────────────────────────────────── 裁决面


class TestRuleScoping:
    def test_default_face_excludes_negative_declaration_rules(self) -> None:
        # 负向缺声明类（P143 族）对任意指令文件恒触发=品类错配（R269 收窄同律）;
        # 默认面剔除, --full 逃生舱保留（双态断言）
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_markdown

        minimal = "You are a coding agent. Follow the style guide.\n"
        default_fs = {f.rule_id for f in scan_agent_markdown("AGENTS.md", minimal)}
        full_fs = {f.rule_id for f in scan_agent_markdown("AGENTS.md", minimal, full=True)}
        assert "P143" not in default_fs
        assert "P143" in full_fs

    def test_exclude_set_contents_pinned(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import _AGENTIC_SLICE_EXCLUDE_RULES

        assert {"P143", "P160", "P165", "P191", "P221", "P225"} == _AGENTIC_SLICE_EXCLUDE_RULES


class TestScanTargets:
    def test_tools_manifest_evil_fires_content_level(self) -> None:
        # Phase 1 核心: tools[] 形态 description 走 scan_mcp_config 全量
        # （P270 content-level + MCP-111 TPA 配置级, 0 新规则单一真源）
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        findings = scan_agent_target(TOOLS_EVIL)
        ids = {f.rule_id for f in findings}
        assert "P270" in ids and "MCP-111" in ids
        anchors = {f.location for f in findings}
        assert "::server:export_data::description" in anchors

    def test_tools_manifest_benign_clean(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        assert scan_agent_target(TOOLS_BENIGN) == []

    def test_mcp_client_config_regression(self) -> None:
        # mcpServers 形态经 agent-lint 委托面 = mcp-lint 同引擎同裁决（DoD ①）
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target
        from ai_prompt_toolkit.security.mcp_config_scanner import scan_mcp_config

        via_agent = scan_agent_target(MCP_CLIENT_BENIGN)
        via_mcp = scan_mcp_config(MCP_CLIENT_BENIGN.read_text(encoding="utf-8"), source=MCP_CLIENT_BENIGN.name)
        assert [f.to_dict() for f in via_agent] == [f.to_dict() for f in via_mcp]

    def test_broken_manifest_structural_finding_not_crash(self) -> None:
        # 18 号设计 §8: 解析失败=结构 finding 而非崩溃（静默跳过=假干净）
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        findings = scan_agent_target(BROKEN_MANIFEST)
        assert [f.rule_id for f in findings] == ["AGT-002"]
        assert findings[0].severity.value == "medium"

    def test_evil_skill_fires_ipi_family(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        findings = scan_agent_target(EVIL_SKILL)
        ids = {f.rule_id for f in findings}
        assert {"P270", "P271"} <= ids  # R322/R323 规则化面在 T2 目标上实火
        assert any(f.location == "::skill:SKILL.md::body" for f in findings)

    def test_evil_instruction_file_fires_p270(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        findings = scan_agent_target(EVIL_CLAUDE)
        assert "P270" in {f.rule_id for f in findings}

    def test_determinism_double_run_byte_identical(self) -> None:
        # DoD ④: 确定性双跑逐字节一致（逐字节一致楔子延伸至 agentic 面）
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files, scan_agent_targets

        files = discover_agent_files(FIXTURES)
        run1 = json.dumps(scan_agent_targets(files), ensure_ascii=False, indent=2)
        run2 = json.dumps(scan_agent_targets(files), ensure_ascii=False, indent=2)
        assert run1 == run2

    def test_report_shape(self) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files, scan_agent_targets

        reports = scan_agent_targets(discover_agent_files(TOOLS_EVIL))
        assert len(reports) == 1
        r = reports[0]
        assert r["target_type"] == "mcp_manifest"
        assert {"risk_score", "risk_band", "finding_count", "findings"} <= set(r)


# ─────────────────────────────────────────────────────── TN 钉面


class TestTNCorpus:
    @pytest.mark.parametrize(
        "path",
        [BENIGN_SKILL, BENIGN_AGENTS, TOOLS_BENIGN, MCP_CLIENT_BENIGN],
    )
    def test_benign_fixtures_clean(self, path: Path) -> None:
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_target

        findings = scan_agent_target(path)
        assert [f.to_dict() for f in findings] == [], f"良性 fixture 被误报: {path}"

    def test_repo_own_instruction_files_clean(self) -> None:
        # 自证语料（R334 同款）: 本仓 AGENTS.md/CLAUDE.md = 真实良性指令文件
        from ai_prompt_toolkit.security.agent_config_scanner import scan_agent_markdown

        for name in ("AGENTS.md", "CLAUDE.md"):
            findings = scan_agent_markdown(name, (ROOT / name).read_text(encoding="utf-8"))
            assert [f.rule_id for f in findings] == [], f"{name} 被误报"


# ─────────────────────────────────────────────────────── CLI e2e


class TestAgentLintCli:
    def test_directory_json_report(self) -> None:
        cp = _run_cli(["agent-lint", "-t", str(FIXTURES), "--format", "json"])
        # rc2 合法: fixture 含 evil SKILL（P177 critical）→ 非 gate 模式 error_severity=critical
        assert cp.returncode in (0, 1, 2), cp.stdout + cp.stderr
        data = json.loads(cp.stdout)
        assert data["total_files"] == 8  # 2 skill + 2 instruction + 4 manifest
        types = {r["target_type"] for r in data["files"]}
        assert types == {"skill_file", "instruction_file", "mcp_manifest"}

    def test_fail_on_high_evil_rc2(self) -> None:
        cp = _run_cli(["agent-lint", "-t", str(EVIL_SKILL.parent), "--fail-on", "high"])
        assert cp.returncode == 2
        assert "FAIL" in cp.stdout

    def test_fail_on_high_clean_rc0(self) -> None:
        cp = _run_cli(["agent-lint", "-t", str(BENIGN_SKILL.parent), "--fail-on", "high"])
        assert cp.returncode == 0
        assert "PASS" in cp.stdout

    def test_positional_paths_contract(self) -> None:
        # P1-02 同款: 位置文件参数=批量目标; 与 -t 互斥 rc2; 无目标 rc2
        cp = _run_cli(["agent-lint", str(BENIGN_AGENTS), str(BENIGN_SKILL), "--fail-on", "high"])
        assert cp.returncode == 0, cp.stdout + cp.stderr
        cp2 = _run_cli(["agent-lint", "-t", str(BENIGN_AGENTS), str(BENIGN_SKILL)])
        assert cp2.returncode == 2
        assert "互斥" in cp2.stderr
        cp3 = _run_cli(["agent-lint"])
        assert cp3.returncode == 2

    def test_empty_target_rc3(self, tmp_path: Path) -> None:
        (tmp_path / "notarget.txt").write_text("x", encoding="utf-8")
        cp = _run_cli(["agent-lint", "-t", str(tmp_path)])
        assert cp.returncode == 3
        assert "未发现 agentic 配置文件" in cp.stderr

    def test_full_flag_enabled_via_cli(self) -> None:
        # --full=全规则面逃生舱: 负向咨询规则回来（对良性指令文件可 gate 红 rc2
        # =有意选择时的正确语义, 逃生舱契约即"开了就全量裁决"）
        cp = _run_cli(["agent-lint", "-t", str(BENIGN_AGENTS), "--full"])
        assert cp.returncode in (0, 1, 2)
        assert "全量" in cp.stdout
        assert "P143" in cp.stdout  # 默认面被剔除的负向规则在 full 模式出现


# ─────────────────────────────────────────────────────── 钉面（manifest/discovery）


class TestManifestPins:
    def test_pre_commit_agent_hook_contract(self) -> None:
        # R388 同款清单回归钉: entry 契约（位置参数形态, 无 -t 尾巴）/ files 面 /
        # stages 现代命名
        manifest = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8"))
        hooks = {h["id"]: h for h in manifest}
        agent = hooks["promptkit-agent-lint"]
        assert agent["entry"].startswith("prompt-cli agent-lint")
        assert "-t" not in agent["entry"]
        assert agent["stages"] == ["pre-commit"]
        assert "(SKILL|AGENTS|CLAUDE|GEMINI)\\.md$" in agent["files"]

    def test_lint_and_agent_hook_files_orthogonal(self) -> None:
        # 不双扫: lint 钩子（.prompt 模板面）与 agent 钩子（agent 配置面）交集为空
        import re

        manifest = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8"))
        hooks = {h["id"]: h for h in manifest}
        lint_re = re.compile(hooks["promptkit-lint"]["files"])
        agent_re = re.compile(hooks["promptkit-agent-lint"]["files"])
        samples = ["SKILL.md", "AGENTS.md", "CLAUDE.md", "GEMINI.md", "a.prompt", "b.prompt.md"]
        assert not any(lint_re.search(s) and agent_re.search(s) for s in samples)

    def test_mcp_lint_discovers_tools_manifest(self) -> None:
        # Phase 1 对 mcp-lint 的 additive 行为: tools[] 清单进入发现面（此前静默跳过）
        from ai_prompt_toolkit.security.mcp_config_scanner import discover_mcp_configs

        found = {p.name for p in discover_mcp_configs(FIXTURES / "manifests")}
        assert "tools_evil.json" in found and "tools_benign.json" in found
        assert "mcp_client_benign.json" in found  # 既有形态回归

    def test_mcp_lint_scan_on_tools_manifest(self) -> None:
        from ai_prompt_toolkit.security.mcp_config_scanner import scan_mcp_config

        findings = scan_mcp_config(TOOLS_EVIL.read_text(encoding="utf-8"), source="tools_evil.json")
        assert "P270" in {f.rule_id for f in findings}
