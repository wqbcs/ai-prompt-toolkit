r"""R396: `quickstart` —— 把只能 import 的 onboarding 向导接成 CLI 入口。

实测背景（v67.34.175）：

```bash
$ grep -rn "run_onboarding" --include=*.py src/
src/ai_prompt_toolkit/onboarding/__init__.py:103:def run_onboarding(...):   # 只有定义
$ python -m ai_prompt_toolkit --help | grep -i "quickstart\|onboard"
（无输出 —— 三层向导对新用户完全不可达）
$ grep -rn "run_onboarding" --include=*.py tests/
tests/test_onboarding.py:10: run_onboarding(...)                            # 唯一调用者
```

向导本身是完整的（3 步 + 逐步反馈 + 失败定位 + 幂等复跑），缺的只是"接线"：
参数解析、输出通道、退出码。本轮不复制任何步骤代码，`run_onboarding` 仍是唯一真源。

契约（沿用 R393 的 stdio 纪律）：
  - `--json` → stdout 只有 JSON（向导的逐步骤 `print` 必须抑制, 否则机器面污染）;
  - 默认人读面 → 逐步框 + 结尾三行摘要（`quickstart` 的"感觉不到引导"体验）;
  - 失败步骤 → exit 2; lint/scan 发现数不算失败（空模板必然有 finding）;
  - 目标不可写（路径是文件）→ 一行错误 + exit 2, 不是 traceback。
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from click.testing import CliRunner

from ai_prompt_toolkit.cli_core import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _cli(*args: str) -> object:
    return CliRunner().invoke(main, list(args), catch_exceptions=False)


class TestQuickstartHumanFace:
    def test_creates_scaffold_and_summary(self, tmp_path: Path) -> None:
        target = tmp_path / "proj"
        result = _cli("quickstart", "-t", str(target))
        assert result.exit_code == 0, result.stderr
        assert (target / "templates" / "hello.md").exists()
        assert (target / "context.json").exists()
        assert (target / "README.md").exists()
        assert "引导完成!" in result.stdout
        assert "引导摘要 | 步骤 3/3" in result.stdout

    def test_non_interactive_skips_step_boxes_keeps_summary(self, tmp_path: Path) -> None:
        target = tmp_path / "proj"
        result = _cli("quickstart", "-t", str(target), "--non-interactive")
        assert result.exit_code == 0, result.stderr
        assert "Step 1/3" not in result.stdout  # 分步框被抑制
        assert "引导摘要" in result.stdout

    def test_second_run_is_idempotent(self, tmp_path: Path) -> None:
        target = tmp_path / "proj"
        _cli("quickstart", "-t", str(target), "--non-interactive")
        hello = target / "templates" / "hello.md"
        hello.write_text(hello.read_text(encoding="utf-8") + "\n用户改动\n", encoding="utf-8")
        result = _cli("quickstart", "-t", str(target), "--non-interactive")
        assert result.exit_code == 0, result.stderr
        assert "新文件 0" in result.stdout
        assert "用户改动" in hello.read_text(encoding="utf-8")  # 不覆盖已有文件


class TestQuickstartMachineFace:
    def test_json_is_pure_and_parseable(self, tmp_path: Path) -> None:
        target = tmp_path / "proj"
        result = _cli("quickstart", "-t", str(target), "--json")
        payload = json.loads(result.stdout)  # 逐步输出必须已抑制
        assert payload["_report_type"] == "quickstart"
        assert payload["steps_completed"] == 3
        assert payload["files_created"] == 6
        assert payload["errors"] == []
        assert payload["target"] == str(target.resolve())
        assert result.stderr == ""

    def test_json_suppresses_human_summary(self, tmp_path: Path) -> None:
        result = _cli("quickstart", "-t", str(tmp_path / "p"), "--json")
        assert "引导完成" not in result.stdout
        assert "Step 1/3" not in result.stdout
        json.loads(result.stdout)

    def test_findings_are_reported_as_ints(self, tmp_path: Path) -> None:
        payload = json.loads(_cli("quickstart", "-t", str(tmp_path / "p"), "--json").stdout)
        assert isinstance(payload["lint_findings"], int)
        assert isinstance(payload["scan_findings"], int)
        assert payload["lint_findings"] >= 0


class TestQuickstartFailureSurface:
    def test_failed_step_exits_2_and_reports(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        import ai_prompt_toolkit.onboarding as onboarding

        def _boom(_base: Path) -> str:
            raise RuntimeError("模拟编译失败")

        monkeypatch.setattr(onboarding, "_compile_hello", _boom)
        result = _cli("quickstart", "-t", str(tmp_path / "p"))
        assert result.exit_code == 2
        assert "模拟编译失败" in result.stderr

    def test_failed_step_json_still_valid(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        import ai_prompt_toolkit.onboarding as onboarding

        def _boom(_base: Path) -> str:
            raise RuntimeError("模拟编译失败")

        monkeypatch.setattr(onboarding, "_compile_hello", _boom)
        result = _cli("quickstart", "-t", str(tmp_path / "p"), "--json")
        assert result.exit_code == 2
        payload = json.loads(result.stdout)  # 失败路径也不许污染机器面
        assert payload["steps_completed"] == 1
        assert any("模拟编译失败" in e for e in payload["errors"])

    def test_target_is_a_file_gives_clean_error(self, tmp_path: Path) -> None:
        """目标路径是文件时, base.mkdir 会抛 OSError —— 不能吐 traceback。"""
        blocker = tmp_path / "blocker"
        blocker.write_text("not a dir", encoding="utf-8")
        result = _cli("quickstart", "-t", str(blocker))
        assert result.exit_code == 2
        assert "无法在" in result.stderr
        assert "Traceback" not in result.output


class TestRegistration:
    def test_command_is_registered(self) -> None:
        result = _cli("--help")
        assert "quickstart" in result.stdout

    def test_help_advertises_three_steps(self) -> None:
        result = _cli("quickstart", "--help")
        assert "3步上手引导" in result.stdout
        assert "--json" in result.stdout
