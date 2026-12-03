"""R382 P4-05: 输出适配器注册表契约(接口面, 与黄金快照正交)。

验收对应 02 总板 P4-05: "新格式=加 adapter 不改内核" — 这里用一个进程内
自定义 adapter 证明扩展开口存在, 且未知格式给出可行动报错。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ai_prompt_toolkit import output_adapters as oa  # noqa: E402
from ai_prompt_toolkit.linter.linter import PromptLinter  # noqa: E402

SECRET_MD = "API key: sk-ant-api03-abcdef1234567890abcdef1234567890\n请处理数据。\n"


def _lint_results(tmp_path: Path) -> list:
    target = tmp_path / "secret.md"
    target.write_text(SECRET_MD, encoding="utf-8")
    return [PromptLinter().lint(str(target), SECRET_MD)]


def test_registry_covers_all_formats():
    # R390: 4 → 6(GitHub 注解 / GitLab Code Quality); R399: 6 → 7(GitLab SAST)
    assert oa.available_formats() == ("cli", "json", "sarif", "summary", "github", "gitlab", "gitlab-sast")
    for name in ("cli", "json", "sarif", "summary", "github", "gitlab", "gitlab-sast"):
        assert oa.get_adapter(name).format_name == name


def test_unknown_format_error_is_actionable():
    with pytest.raises(ValueError) as exc:
        oa.get_adapter("yaml")
    msg = str(exc.value)
    assert "yaml" in msg
    assert "cli" in msg and "json" in msg and "sarif" in msg and "summary" in msg


def test_new_format_is_additive_adapter(monkeypatch, tmp_path: Path):
    """P4-05 核心验收: 新格式只需注册 adapter, 内核渲染分支零改动。"""

    class LineCountAdapter:
        format_name = "linecount"

        def render(self, view: oa.LintOutputView) -> str:
            return f"files={view.total_files} findings={view.total_findings}"

    monkeypatch.setitem(oa._ADAPTERS, "linecount", LineCountAdapter())
    view = oa.LintOutputView(total_files=2, total_findings=5)
    assert oa.get_adapter("linecount").render(view) == "files=2 findings=5"


def test_cli_adapter_hint_is_view_driven(tmp_path: Path):
    results = _lint_results(tmp_path)
    view = oa.LintOutputView(results=results, fix_hint=False)
    plain = oa.get_adapter("cli").render(view)
    assert plain, "固定攻击文本必须产生 finding 行"
    assert not any(line.strip().startswith("修复:") for line in plain)

    view.fix_hint = True
    with_hint = oa.get_adapter("cli").render(view)
    assert any(line.strip().startswith("修复:") for line in with_hint)


def test_build_lint_report_is_neutral_and_deterministic(tmp_path: Path):
    results = _lint_results(tmp_path)
    view = oa.LintOutputView(
        results=results,
        target="secret.md",
        total_files=1,
        total_findings=sum(len(r.findings) for r in results),
        average_score=60.0,
    )
    report = oa.build_lint_report(view)
    assert set(report) == {"_report_type", "lint_target", "total_files", "average_score", "total_findings", "results"}
    assert report["_report_type"] == "lint"
    assert oa.get_adapter("json").render(view) == oa.JsonAdapter().render(view)
    # 确定性: 同 view 两次序列化逐字节一致
    assert oa.get_adapter("json").render(view) == oa.get_adapter("json").render(view)
