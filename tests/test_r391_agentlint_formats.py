"""R391 F1: agent-lint 的 CI 格式面与 lint 对齐（github 注解 / gitlab Code Quality）。

设计口径（docs/planning/R391_agentlint_ci与frontmatter策略.md §2 F1 / §3）:
- 单一真源: 复用 `output_adapters` 六路注册表 + `_finding_path`/转义/指纹,
  **零复制 emitter**（agent-lint 只负责把 report 转成 `LintOutputView`）;
- agent finding 的 `location` 是切片锚（`::skill:<file>::frontmatter:<key>`）而非
  行号 → GitHub 注解省略 `line/col`、GitLab 不写 `lines.begin`、SARIF 文件级 result;
  定位信息由描述文本内嵌的 `[anchor]` 前缀承载（R389 契约）, 不伪造行号;
- 机器通道 stdout 纯净: 只出现注解行/JSON 体, 无摘要/进度/引导;
- 确定性: 同一输入双跑逐字节一致（无时钟/环境读取）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EVIL_SKILL = ROOT / "tests" / "fixtures" / "agent_configs" / "skills" / "evil_setup"
SUBAGENTS = ROOT / "tests" / "fixtures" / "agent_subagents"
AGENTS_DIR = SUBAGENTS / ".claude" / "agents"


def _run(args: list[str], cwd: Path = ROOT, timeout: int = 180) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [sys.executable, "-m", "ai_prompt_toolkit", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=timeout,
    )


class TestViewBridge:
    def test_reports_to_view_uses_repo_relative_posix_ids(self) -> None:
        from ai_prompt_toolkit.cli.commands.security_commands import _agent_reports_to_view
        from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files, scan_agent_targets

        reports = scan_agent_targets(discover_agent_files(AGENTS_DIR))
        view = _agent_reports_to_view(reports)
        assert view.total_files == len(reports)
        assert view.total_findings == sum(r["finding_count"] for r in reports)
        for result in view.results:
            assert "\\" not in result.template_id
            assert not result.template_id.startswith(("/", "D:", "C:"))
        assert view.target == ""


class TestAgentLintGithub:
    def test_stdout_is_annotations_only(self) -> None:
        cp = _run(["agent-lint", "-t", str(EVIL_SKILL), "--format", "github"])
        assert cp.returncode == 2, cp.stderr
        lines = [line for line in cp.stdout.splitlines() if line.strip()]
        assert lines
        assert all(line.startswith(("::error ", "::warning ", "::notice ")) for line in lines), cp.stdout
        # 恶意 skill 是 critical → error 级注解
        assert any(line.startswith("::error ") for line in lines)

    def test_annotation_shape(self) -> None:
        cp = _run(["agent-lint", "-t", str(EVIL_SKILL), "--format", "github"])
        line = next(line for line in cp.stdout.splitlines() if line.startswith("::error "))
        # 文件级: 只有 file/title, 无 line/col（切片锚不是行号）
        assert "file=tests/fixtures/agent_configs/skills/evil_setup/SKILL.md" in line
        assert ",line=" not in line and ",col=" not in line
        assert ",title=prompt-cli (P" in line
        # 定位锚保留在消息体（描述内嵌 [::skill:...] 前缀）
        assert "::[::skill:SKILL.md::" in line

    def test_output_file_is_audit_copy(self, tmp_path: Path) -> None:
        out = tmp_path / "annotations.txt"
        cp = _run(["agent-lint", "-t", str(EVIL_SKILL), "--format", "github", "-o", str(out)])
        assert cp.returncode == 2, cp.stderr
        saved = out.read_text(encoding="utf-8")
        assert saved.startswith(("::error ", "::warning ", "::notice "))
        assert saved.endswith("\n")
        # stdout 已经逐行打印同一批注解（留档是副本, 不是唯一通道）
        assert saved.splitlines()[0] in cp.stdout


class TestAgentLintGitlab:
    def test_schema_and_severity_mapping(self) -> None:
        cp = _run(["agent-lint", "-t", str(AGENTS_DIR), "--format", "gitlab"])
        assert cp.returncode == 2, cp.stderr
        doc = json.loads(cp.stdout)
        assert isinstance(doc, list) and doc
        for item in doc:
            assert {"description", "check_name", "fingerprint", "severity", "location"} <= set(item)
            assert item["location"]["path"].startswith("tests/fixtures/agent_subagents/")
            assert "\\" not in item["location"]["path"]
            assert len(item["fingerprint"]) == 32
            assert all(c in "0123456789abcdef" for c in item["fingerprint"])
            assert item["severity"] in {"info", "minor", "major", "critical", "blocker"}
            # 切片锚不是行号 → 不写 lines.begin
            assert "lines" not in item["location"]
        by_rule = {item["check_name"]: item for item in doc}
        # AGT-202(HIGH)→major；AGT-201/203(MEDIUM)→minor；AGT-204(LOW)→info
        assert by_rule["AGT-202"]["severity"] == "major"
        assert by_rule["AGT-201"]["severity"] == "minor"
        assert by_rule["AGT-204"]["severity"] == "info"

    def test_fingerprint_stable_across_runs(self) -> None:
        first = _run(["agent-lint", "-t", str(AGENTS_DIR), "--format", "gitlab"])
        second = _run(["agent-lint", "-t", str(AGENTS_DIR), "--format", "gitlab"])
        assert first.stdout == second.stdout

    def test_output_file_no_bom(self, tmp_path: Path) -> None:
        out = tmp_path / "gl-code-quality-report.json"
        cp = _run(["agent-lint", "-t", str(AGENTS_DIR), "--format", "gitlab", "-o", str(out)])
        assert cp.returncode == 2, cp.stderr
        raw = out.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert isinstance(json.loads(raw.decode("utf-8")), list)
        # 有 --output 时 stdout 不喷大 JSON（与 lint 同口径）
        assert not cp.stdout.strip().startswith("[")


class TestMachineChannelPurity:
    @pytest.mark.parametrize("fmt", ["json", "sarif", "github", "gitlab"])
    def test_no_decorative_text(self, fmt: str) -> None:
        cp = _run(["agent-lint", "-t", str(EVIL_SKILL), "--format", fmt])
        assert "共 " not in cp.stdout  # cli 摘要不进机器通道
        assert "Risk " not in cp.stdout
        assert "↳" not in cp.stdout

    def test_unknown_format_rejected(self) -> None:
        cp = _run(["agent-lint", "-t", str(EVIL_SKILL), "--format", "xml"])
        assert cp.returncode == 2
        assert "Invalid value" in cp.stderr or "invalid choice" in cp.stderr.lower()


class TestPreCommitFilesSurface:
    def test_hook_files_match_subagent_paths(self) -> None:
        # R391: 钩子 files 面必须覆盖 `<隐藏目录>/agents/*.md`, 且不抢 lint 钩子辖区
        import re

        import yaml

        manifest = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8"))
        hooks = {h["id"]: h for h in manifest}
        agent_re = re.compile(hooks["promptkit-agent-lint"]["files"])
        lint_re = re.compile(hooks["promptkit-lint"]["files"])
        matched = [".claude/agents/reviewer.md", "sub/.codeartsdoer/agents/x.md", ".claude/agents/deep.md"]
        for sample in matched:
            assert agent_re.search(sample), sample
            assert not lint_re.search(sample), sample
        # 非隐藏 agents 文档不归本钩子（品类边界）
        assert not agent_re.search("docs/agents/plain.md")
