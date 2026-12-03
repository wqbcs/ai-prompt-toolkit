"""R394: CLI 死选项普查 —— 声明了参数却从不读取的选项（含连带真缺陷）。

起点是一条可复跑的静态取证（AST 扫描所有 `@main.command`）：

```python
for fn in click 命令函数:
    decs = click.option/argument
    unused = 参数名 - 函数体内出现的 Name
```

v67.34.174 基线结果（4 处，全部为**真死选项**，不是误报）：

| 命令 | 死选项 | 实际后果 |
|---|---|---|
| `token --format json` | `fmt` 从不读取 | 传 json 仍打人类可读文本（emoji/表格）, 机器无法消费 |
| `token --compare -o` | `output` 仅在非 compare 分支使用 | 对比模式完全忽略 `-o`, 静默丢弃 |
| `eval-multi --quick` | `quick` 从不读取 | 声称"仅评估 TOP10 核心维度", 实际跑满 130 维 |
| `compile --config` | `config` 从不读取 | 传了 YAML 配置零效果（branch 不翻） |
| `init --non-interactive` | `non_interactive` 从不读取 | 传不传同一套行为, 选项纯装饰 |

连带发现（同一批命令里的真实缺陷）：

- `eval-multi` 的 Markdown 表头用 `"|".join(f" {n} |")` —— 分隔符与单元格自带竖线叠加,
  产出 `| 维度 | a.md || b.md |`（多一列空单元格, 渲染错位）。
- `init --ci` 帮助文案承诺「GitHub Action + Docker + pre-commit」, 实际只写 workflow。

本轮不只修四处，还把"死选项"变成可门禁的不变量（`test_no_unread_click_option`），
以后任何人加选项忘接线，测试直接红。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from ai_prompt_toolkit.cli_core import main

SRC = Path(__file__).resolve().parent.parent / "src" / "ai_prompt_toolkit"


def _cli(*args: str) -> object:
    return CliRunner().invoke(main, list(args), catch_exceptions=False)


# ─────────────────────────────────────────── 不变量：没有死选项


def test_no_unread_click_option() -> None:
    """任何 click 命令声明了选项却从不读取 → 失败（死选项防腐）。"""
    offenders: list[tuple[str, str, list[str]]] = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
            decorators = [d for d in fn.decorator_list if "click.option" in ast.unparse(d)]
            if not decorators:
                continue
            params = {a.arg for a in (*fn.args.args, *fn.args.kwonlyargs)}
            used = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
            unused = sorted(p for p in params - used if not p.startswith("_"))
            if unused:
                offenders.append((path.name, fn.name, unused))
    assert not offenders, f"click 选项声明后从未读取（死选项）: {offenders}"


# ─────────────────────────────────────────── token：机器面 + 落盘


@pytest.fixture
def prompt_file(tmp_path: Path) -> Path:
    p = tmp_path / "p.md"
    p.write_text("角色: 翻译助手。\n\n请把用户输入翻译成英文, 只输出译文。\n", encoding="utf-8")
    return p


class TestTokenFormat:
    def test_json_is_pure_and_parseable(self, prompt_file: Path) -> None:
        result = _cli("token", "-t", str(prompt_file), "--format", "json")
        payload = json.loads(result.stdout)  # 整体可 parse = 此前死选项已接线
        assert payload["_report_type"] == "token_analysis"
        assert payload["total_files"] == 1
        assert payload["files"][0]["path"] == "p.md"
        assert payload["files"][0]["analysis"]["estimate"]["estimated_tokens"] >= 1

    def test_json_with_output_writes_file_only(self, prompt_file: Path, tmp_path: Path) -> None:
        out = tmp_path / "tokens.json"
        result = _cli("token", "-t", str(prompt_file), "--format", "json", "-o", str(out))
        assert result.stdout == ""
        assert "报告:" in result.stderr
        assert json.loads(out.read_text(encoding="utf-8"))["total_files"] == 1

    def test_compare_honours_output(self, prompt_file: Path, tmp_path: Path) -> None:
        """`--compare -o` 此前静默忽略 -o（只在非 compare 分支写文件）。"""
        out = tmp_path / "compare.json"
        result = _cli("token", "-t", str(prompt_file), "--compare", "--format", "json", "-o", str(out))
        assert result.stdout == ""
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["compare"] is True
        assert payload["files"][0]["compare"]["estimates"]

    def test_cli_face_still_human(self, prompt_file: Path) -> None:
        result = _cli("token", "-t", str(prompt_file))
        assert "Token分析" in result.stdout
        assert "Token数" in result.stdout
        with pytest.raises(json.JSONDecodeError):
            json.loads(result.stdout)


# ─────────────────────────────────────────── eval-multi：--quick 与表格正确性


@pytest.fixture
def two_prompts(tmp_path: Path) -> tuple[str, str]:
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("角色: 翻译助手。\n\n请翻译成英文。\n", encoding="utf-8")
    b.write_text("角色: 代码审查员。\n\n请审查代码并给出改进建议, 输出 Markdown 表格。\n", encoding="utf-8")
    return str(a), str(b)


class TestEvalMultiQuick:
    def test_quick_runs_only_core_ten_dimensions(self, two_prompts: tuple[str, str]) -> None:
        from ai_prompt_toolkit.evaluator import CORE_DIMENSION_IDS

        assert len(CORE_DIMENSION_IDS) == 10
        result = _cli("eval-multi", "-t", f"{two_prompts[0]},{two_prompts[1]}", "--quick")
        assert result.exit_code == 0, result.stderr
        assert f"(quick: {len(CORE_DIMENSION_IDS)} 核心维度)" in result.stdout
        rows = [line for line in result.stdout.splitlines() if line.startswith("| D")]
        assert [row.split("|")[1].strip() for row in rows] == list(CORE_DIMENSION_IDS)

    def test_full_mode_has_no_quick_marker(self, two_prompts: tuple[str, str]) -> None:
        result = _cli("eval-multi", "-t", f"{two_prompts[0]},{two_prompts[1]}")
        assert "quick:" not in result.stdout
        rows = [line for line in result.stdout.splitlines() if line.startswith("| D")]
        assert len(rows) == 20  # 全量模式仍只打印前 20 维明细（历史行为）

    def test_markdown_table_has_no_phantom_column(self, two_prompts: tuple[str, str]) -> None:
        """`"|".join(f" {n} |")` 会多出一列空单元格 —— 表头/分隔行单元格数必须一致。"""
        result = _cli("eval-multi", "-t", f"{two_prompts[0]},{two_prompts[1]}")
        lines = [line for line in result.stdout.splitlines() if line.startswith("|")]
        assert len(lines) >= 3
        widths = {len(line.split("|")[1:-1]) for line in lines}
        assert widths == {3}, f"表格列数不一致（1 个维度列 + 2 个目标列）: {widths}"

    def test_preset_matrix_quick(self, two_prompts: tuple[str, str]) -> None:
        result = _cli(
            "eval-multi",
            "-t",
            f"{two_prompts[0]},{two_prompts[1]}",
            "--presets",
            "default,security-heavy",
            "--quick",
        )
        assert result.exit_code == 0, result.stderr
        assert "(quick: 10 核心维度)" in result.stdout
        matrix_rows = [line for line in result.stdout.splitlines() if line.startswith("| a.md")]
        assert matrix_rows and matrix_rows[0].count("|") == 5


# ─────────────────────────────────────────── compile：--config 接线


COMPILE_TEMPLATE = """# 翻译助手

{{#if model == gpt-4o}}
你是 GPT-4o 翻译助手。
{{else}}
你是通用翻译助手。
{{/if}}
"""


class TestCompileConfig:
    @pytest.fixture
    def template(self, tmp_path: Path) -> Path:
        p = tmp_path / "tpl.md"
        p.write_text(COMPILE_TEMPLATE, encoding="utf-8")
        return p

    def test_config_flips_branch(self, template: Path, tmp_path: Path) -> None:
        """此前 `--config` 是死选项: 传了 YAML 也走默认分支。"""
        cfg = tmp_path / "cfg.yaml"
        cfg.write_text("model: gpt-4o\nlanguage: zh-CN\n", encoding="utf-8")
        out = tmp_path / "out.md"
        result = _cli("compile", "-s", str(template), "--config", str(cfg), "-o", str(out))
        assert "GPT-4o 翻译助手" in out.read_text(encoding="utf-8")
        assert result.exit_code == 0

    def test_without_config_uses_default_branch(self, template: Path, tmp_path: Path) -> None:
        out = tmp_path / "out.md"
        _cli("compile", "-s", str(template), "-o", str(out))
        assert "通用翻译助手" in out.read_text(encoding="utf-8")

    def test_context_overrides_config(self, template: Path, tmp_path: Path) -> None:
        cfg = tmp_path / "cfg.yaml"
        cfg.write_text("model: gpt-4o\n", encoding="utf-8")
        ctx = tmp_path / "ctx.json"
        ctx.write_text(json.dumps({"model": "deepseek"}), encoding="utf-8")
        out = tmp_path / "out.md"
        _cli("compile", "-s", str(template), "--config", str(cfg), "-c", str(ctx), "-o", str(out))
        assert "通用翻译助手" in out.read_text(encoding="utf-8")

    def test_non_mapping_config_exits_2(self, template: Path, tmp_path: Path) -> None:
        cfg = tmp_path / "list.yaml"
        cfg.write_text("- 1\n- 2\n", encoding="utf-8")
        result = _cli("compile", "-s", str(template), "--config", str(cfg))
        assert result.exit_code == 2
        assert "YAML 映射" in result.stderr

    def test_broken_yaml_exits_2(self, template: Path, tmp_path: Path) -> None:
        cfg = tmp_path / "broken.yaml"
        cfg.write_text("garbage: [\n", encoding="utf-8")
        result = _cli("compile", "-s", str(template), "--config", str(cfg))
        assert result.exit_code == 2
        assert "不是合法 YAML" in result.stderr


# ─────────────────────────────────────────── init：--non-interactive 与 --ci


class TestInitInteractivity:
    def test_non_interactive_never_asks(self, tmp_path: Path) -> None:
        """显式 --non-interactive 时, 即使 TTY 也不提问（CI 不挂起）。"""
        from ai_prompt_toolkit.cli.commands import template_commands

        assert template_commands._is_interactive(True) is False

    def test_non_tty_is_silent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from ai_prompt_toolkit.cli.commands import template_commands

        class _NoTTY:
            def isatty(self) -> bool:
                return False

        monkeypatch.setattr(template_commands.sys, "stdin", _NoTTY())
        assert template_commands._is_interactive(False) is False

    def test_tty_is_interactive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from ai_prompt_toolkit.cli.commands import template_commands

        class _TTY:
            def isatty(self) -> bool:
                return True

        monkeypatch.setattr(template_commands.sys, "stdin", _TTY())
        assert template_commands._is_interactive(False) is True

    def test_interactive_flow_applies_picks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """交互面：选 harmonyos + 同意生成 CI —— 此前该分支不可达（参数未接线）。"""
        from ai_prompt_toolkit.cli.commands import template_commands

        monkeypatch.setattr(template_commands, "_is_interactive", lambda _n: True)
        target = tmp_path / "proj"
        result = CliRunner().invoke(main, ["init", "-t", str(target)], input="harmonyos\ny\n")
        assert result.exit_code == 0, result.stderr
        assert (target / "prompts" / "harmonyos-dev.md").exists()
        assert (target / ".github" / "workflows" / "prompt-ci.yml").exists()

    def test_interactive_defaults_when_pressing_enter(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from ai_prompt_toolkit.cli.commands import template_commands

        monkeypatch.setattr(template_commands, "_is_interactive", lambda _n: True)
        target = tmp_path / "bare"
        result = CliRunner().invoke(main, ["init", "-t", str(target)], input="\n\n")
        assert result.exit_code == 0, result.stderr
        assert not (target / ".github").exists()
        assert not (target / "prompts" / "harmonyos-dev.md").exists()


class TestInitCiArtifacts:
    def test_ci_writes_workflow_and_precommit(self, tmp_path: Path) -> None:
        target = tmp_path / "proj"
        result = _cli("init", "-t", str(target), "--ci", "--non-interactive")
        assert result.exit_code == 0, result.stderr
        assert (target / ".github" / "workflows" / "prompt-ci.yml").exists()
        assert (target / ".pre-commit-config.yaml").exists()

    def test_ci_does_not_clobber_existing_precommit(self, tmp_path: Path) -> None:
        target = tmp_path / "proj"
        target.mkdir()
        mine = "repos: []\n"
        (target / ".pre-commit-config.yaml").write_text(mine, encoding="utf-8")
        _cli("init", "-t", str(target), "--ci", "--non-interactive")
        assert (target / ".pre-commit-config.yaml").read_text(encoding="utf-8") == mine
