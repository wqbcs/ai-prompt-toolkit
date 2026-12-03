"""CLI命令 — Lint相关命令。

从cli_core.main group导入并注册命令。
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import click

from ai_prompt_toolkit.cli_core import _detect_template_type, main
from ai_prompt_toolkit.cli_helpers import (
    NO_DECORATION_FORMATS,
    echo_status,
    hash_file_map,
    read_prompt_text,
    report_result_dicts,
)
from ai_prompt_toolkit.output_adapters import LintOutputView, build_lint_report, get_adapter

if TYPE_CHECKING:
    from ai_prompt_toolkit.linter.baseline import BaselineSnapshot
    from ai_prompt_toolkit.linter.linter import LintResult
    from ai_prompt_toolkit.types import Finding

# P3-16: summary digest helper(纯函数, 无 IO — 便于单测)
_RANK = {"critical": 0, "high": 1, "medium": 2}

# R378(P5-17/U-02): --color-theme 此前只 set PROMPT_TOOLKIT_THEME 环境变量、全仓无
# 消费者=死选项(虚标能力)。rich Theme 可覆盖进度条 4 个样式键 —— 这是 lint 人类面
# 唯一的 ANSI 出口(机器格式 json/summary 本就排除进度条, 非 TTY 无 ANSI, 行为零漂移)。
# NO_COLOR 语义: rich 内置尊重(no_color=True 时样式整体剥离); 主题名≠"强制上色"开关,
# 故 NO_COLOR=1 优先(no-color.org: 默认应尊重, 不为其提供覆盖开关)。
_COLOR_THEMES: dict[str, dict[str, str]] = {
    "monokai": {
        "bar.complete": "#a6e22e",
        "bar.finished": "#a6e22e",
        "bar.back": "#49483e",
        "progress.spinner": "#66d9ef",
    },
    "solarized": {
        "bar.complete": "#859900",
        "bar.finished": "#859900",
        "bar.back": "#002b36",
        "progress.spinner": "#268bd2",
    },
    "nord": {
        "bar.complete": "#88c0d0",
        "bar.finished": "#88c0d0",
        "bar.back": "#4c566a",
        "progress.spinner": "#81a1c1",
    },
    "dracula": {
        "bar.complete": "#50fa7b",
        "bar.finished": "#50fa7b",
        "bar.back": "#44475a",
        "progress.spinner": "#bd93f9",
    },
}


def _resolve_theme_name(color_theme: str) -> str:
    """CLI 显式 flag > 环境变量 PROMPT_TOOLKIT_THEME > 空(默认无主题)。"""
    if color_theme != "default":
        return color_theme
    return os.environ.get("PROMPT_TOOLKIT_THEME", "").strip()


def _build_color_theme(name: str) -> Any:
    """主题名→rich Theme(未知/空= None=rich 默认配色); rich 缺失时 None(降级无主题)。"""
    styles = _COLOR_THEMES.get(name)
    if not styles:
        return None
    try:
        from rich.theme import Theme
    except ImportError:  # pragma: no cover — rich 为必装依赖, 兜底保可选性
        return None
    return Theme(styles)


def _build_sarif_path_map(templates: list[Any]) -> dict[str, str]:
    """R348: SARIF uri 需目录前缀(PR 标注映射到文件) — template_id 是 basename,
    建 basename→CWD 相对路径(posix 形态)映射; 目标在 CWD 外时回落原路径。

    R349: 不同目录同名文件时 template_id(basename) 无法唯一反推 → 同名 ≥2 的键
    不入 map, 回落裸 basename(R348 前行为), 避免 setdefault 先写者胜确定性指错文件。
    R350: 唯一性语义 = 去重路径数(深审发现) — 同一路径出现 ≥2 次(如单文件抽多条
    prompt)不是「冲突」; R349 版按出现次数判定, len≥2 误降裸 basename(相对 R348
    setdefault 的小幅回归)。纯函数, 便于单测。
    """
    name_to_paths: dict[str, list[str]] = {}
    for _tp in templates:
        _tp_path = _tp if isinstance(_tp, Path) else getattr(_tp, "source", None)
        if not _tp_path:
            continue
        try:
            _rel = Path(_tp_path).resolve().relative_to(Path.cwd().resolve())
        except ValueError:
            _rel = Path(_tp_path)
        _key = getattr(_tp, "name", None)
        if _key:
            name_to_paths.setdefault(_key, []).append(_rel.as_posix())
    return {k: v[0] for k, v in name_to_paths.items() if len(set(v)) == 1}


def _scan_results_to_view(
    all_results: list[Any], templates: list[Any], target: str, advisory: bool = False
) -> LintOutputView:
    """R392: scan 结果 → 中性 ``LintOutputView``(机器格式共用适配器, 零复制 emitter)。

    与 lint 的差别: ScanResult 的 finding 在 ``all_findings``(不是 ``findings``)。
    ``target`` 刻意传空串 —— SARIF/注解的 uri 一律走 ``path_map``(CWD 相对 posix),
    避免单文件目标把绝对 Windows 路径写进报告(Code Scanning 解析不了)。
    """
    from types import SimpleNamespace

    results = [SimpleNamespace(template_id=r.template_id, findings=r.all_findings) for r in all_results]
    return LintOutputView(
        results=results,
        target="",
        templates=templates,
        total_files=len(templates),
        total_findings=sum(len(r.all_findings) for r in all_results),
        path_map=_build_sarif_path_map(templates),
        advisory=advisory,
        # R400-IMP-10: 输入哈希表(键=结果 template_id, 与 lint 同一接线形态)
        input_hashes=hash_file_map((r.template_id, t) for r, t in zip(all_results, templates)),
    )


def _preview_exit_code(all_results: list[LintResult], fail_on: str | None, gate: bool, avg_score: float = 0.0) -> int:
    """P3-16: summary 首行预告退出码 — 与后续 sys.exit 路径同一裁决真源(不另造
    逻辑): gate 面走 QualityGate(3/2/0), 非 gate 面走 determine_exit_code +
    fail_on(该级别及以上→2)。preview 只做预告, 裁决仍以正式 exit 为准。"""
    findings = [f for r in all_results for f in r.findings]
    if gate:
        from ai_prompt_toolkit.linter.quality_gate import QualityGate, verdict_to_exit_code

        return verdict_to_exit_code(QualityGate().evaluate(findings, score=avg_score).verdict)
    # 非 gate: 与正式 exit 路径同一口径(命令尾 determine_exit_code 调用逐字对齐 —
    # has_errors=任一 HIGH 及以上 LintResult, error_severity="high")
    from ai_prompt_toolkit.cli_helpers import determine_exit_code

    has_errors = any(r.has_errors for r in all_results)
    code = determine_exit_code(has_findings=bool(findings), error_severity="high" if has_errors else None)
    if fail_on:
        # 与 fail-on 门禁段同一口径(该级别及以上→2)
        threshold = _RANK[fail_on]
        if any(
            _RANK.get(f.severity.value if hasattr(f.severity, "value") else str(f.severity), 99) <= threshold
            for f in findings
        ):
            code = max(code, 2)
    return code


@main.command(name="audit-waivers")
@click.option("--target", "-t", required=True, help="审计目标(文件或目录)")
@click.option("--format", "fmt", type=click.Choice(["cli", "json"]), default="cli", help="输出格式")
@click.option(
    "--fail-on",
    type=click.Choice(["expired", "no_owner", "unknown_rule"]),
    default=None,
    help="CI 门禁: 存在该状态 waiver 即 FAIL(exit 1)",
)
def audit_waivers_cmd(target: str, fmt: str, fail_on: str | None) -> None:
    """R225-P2-09: waiver 审计 — 列全仓豁免声明, 无 owner/过期/未注册规则告警

    声明语法约定(adoption.md): promptlint:ignore P107 @owner 2026-12-31
    状态: ok(有owner+未过期) / no_owner / expired / unknown_rule(未注册ID或通配符)
    """
    import json as _json
    from datetime import date

    from ai_prompt_toolkit.cli_helpers import discover_templates
    from ai_prompt_toolkit.linter.waivers import parse_waiver_declarations

    files = discover_templates(target)
    if not files:
        click.echo(f"未找到可审计文件: {target}")
        sys.exit(0)

    today = date.today().isoformat()
    all_decls: list[dict[str, str]] = []
    for f in files:
        text = read_prompt_text(f)
        for d in parse_waiver_declarations(text, today=today):
            d["file"] = str(f)
            all_decls.append(d)

    counts = {"ok": 0, "no_owner": 0, "expired": 0, "unknown_rule": 0}
    for d in all_decls:
        counts[d["status"]] = counts.get(d["status"], 0) + 1

    if fmt == "json":
        click.echo(
            _json.dumps(
                {
                    "total_files": len(files),
                    "total_declarations": len(all_decls),
                    "counts": counts,
                    "today": today,
                    "declarations": all_decls,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if fail_on and counts.get(fail_on, 0) > 0:
            sys.exit(1)
        sys.exit(0)
    else:
        click.echo(f"waiver 审计: {len(files)} 文件, {len(all_decls)} 条声明 (基准日 {today})")
        click.echo(
            f"  ok={counts['ok']}  no_owner={counts['no_owner']}  "
            f"expired={counts['expired']}  unknown_rule={counts['unknown_rule']}"
        )
        for d in all_decls:
            mark = {"ok": "✓", "no_owner": "⚠", "expired": "✗", "unknown_rule": "✗"}[d["status"]]
            extra = []
            if d["owner"]:
                extra.append(f"@{d['owner']}")
            if d["expiry"]:
                extra.append(f"至{d['expiry']}")
            if d["unknown_ids"]:
                extra.append(f"未知规则[{d['unknown_ids']}]")
            suffix = f" ({', '.join(extra)})" if extra else ""
            click.echo(f"  {mark} [{d['status']}] {d['file']} 规则[{d['rule_ids'] or '-'}]{suffix}")

    if fail_on and counts.get(fail_on, 0) > 0:
        click.echo(f"Waiver审计门禁: ❌ FAIL | {fail_on} 状态 {counts[fail_on]} 条")
        sys.exit(1)
    if all_decls and any(d["status"] != "ok" for d in all_decls):
        click.echo("提示: 存在非 ok 状态 waiver — 补 owner(@name) 与到期日(YYYY-MM-DD), 过期者移除或重批")
    elif not all_decls:
        click.echo("✓ 无 waiver 声明")
    sys.exit(0)


@main.command(name="explain")
@click.argument("rule_id")
@click.option("--json", "as_json", is_flag=True, help="以 JSON 输出(供工具链/脚本消费)")
@click.option(
    "--no-metrics",
    is_flag=True,
    help="跳过双基线实测(免 ~1.6s 基线运行, 仅渲染规则元信息)",
)
def explain_cmd(rule_id: str, as_json: bool, no_metrics: bool) -> None:
    """P2-10: 规则解释页 — 单规则详情(是什么/为何是问题/怎么修/OWASP 映射/探针覆盖/静默指引)。

    数据全部来自项目内单一真源(规则注册表 / golden 探针 / 双基线实测 /
    OWASP LLM Top 10 2026 映射), 渲染为纯函数, 离线可跑、零 LLM 成本 —
    与产品"逐字节一致"楔子对齐。本命令顺带补 R235-P3-16 digest 里
    `prompt-cli explain <规则ID>` 的悬空引用断链(此前该命令不存在)。
    """
    from ai_prompt_toolkit.linter.rule_explainer import (
        format_explanation_markdown,
        get_rule_explanation,
    )

    e = get_rule_explanation(rule_id, include_metrics=not no_metrics)
    if e.get("error") == "rule_not_found":
        click.echo(f"未找到规则: {e['rule_id']}", err=True)
        click.echo("用法: prompt-cli explain <规则ID>   (规则ID形如 P001, 见 docs/reference/rules.md)", err=True)
        sys.exit(1)
    if as_json:
        click.echo(json.dumps(e, ensure_ascii=False, indent=2))
    else:
        click.echo(format_explanation_markdown(e))
    sys.exit(0)


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@click.option("-t", "-s", "--target", help="Lint目标(文件或目录) — --stdio 模式无需(协议内传text); -t 与 -s 同义")
@click.option(
    "--config",
    "config_path",
    help="Lint配置YAML文件路径(新格式: severity_threshold/exclude_categories/include_categories等)",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "html", "cli", "sarif", "summary", "github", "gitlab", "gitlab-sast"]),
    default="cli",
    help="输出格式(github=Actions 行内注解, gitlab=Code Quality JSON)",
)
@click.option("--fix", is_flag=True, help="自动修复可修复的问题")
@click.option("--dry-run", is_flag=True, help="干运行: 预览修复内容但不实际修改文件(需配合--fix)")
@click.option("--interactive", "-i", is_flag=True, help="交互式修复: 逐条确认每个修复")
@click.option("--output", "-o", help="报告输出路径")
@click.option("--gate", is_flag=True, help="启用Quality Gate(CI模式，按verdict决定退出码)")
@click.option(
    "--fail-on",
    "fail_on",
    type=click.Choice(["critical", "high", "medium"]),
    default=None,
    help="显式CI门禁: 指定级别及以上findings>0时退出码2(比--gate更直接的级别门禁)",
)
@click.option(
    "--advisory",
    is_flag=True,
    help="观察模式(R399): GitHub 注解全降 ::notice + 退出码恒 0 — 首次接入/CI 试跑用, 默认行为零变化",
)
@click.option(
    "--fail-on-waiver",
    "fail_on_waiver",
    is_flag=True,
    help="豁免审计门禁: 任何文件的waiver实际生效(压制≥1条finding)即退出码2 — 严格CI禁新增豁免",
)
@click.option("--multimodal", "-mm", is_flag=True, help="启用多模态Lint检查(图片引用/格式/可访问性)")
@click.option(
    "--color-theme",
    type=click.Choice(["default", "monokai", "solarized", "nord", "dracula"]),
    default="default",
    help="颜色主题(仅进度条; NO_COLOR=1 时一律无色)",
)
@click.option("--html", "html_report", is_flag=True, help="生成交互式HTML报告(同--format html)")
@click.option("--changed", "changed_only", is_flag=True, help="增量模式: 仅lint git变更/未提交文件")
@click.option("--cache-dir", "cache_dir", type=click.Path(), help="增量缓存目录(默认.prompt-toolkit-cache/)")
@click.option("--tui", "tui_mode", is_flag=True, help="TUI交互式浏览: Rich树形+表格展示lint结果")
@click.option("--watch", is_flag=True, help="实时监听: 文件变更时自动重新lint")
@click.option("--ci", "ci_mode", is_flag=True, help="CI模式: 精简输出+exit code(适合pipeline)")
@click.option("--diff", "show_diff", is_flag=True, help="修复差异: 展示修复前后对比(类似git diff)")
@click.option("--profile", "profile_mode", is_flag=True, help="性能分析: 显示每条规则执行耗时")
@click.option("--owasp-report", "owasp_report", is_flag=True, help="OWASP映射覆盖率报告")
@click.option("--rules-search", "rules_search", help="规则搜索: 按关键词搜索规则(如injection/privacy/LLM01)")
@click.option("--ignore-file", "ignore_file", help="忽略文件路径(默认.promptignore)")
@click.option("--statistics", "statistics_mode", is_flag=True, help="规则命中率统计: 显示每条规则命中次数和占比")
@click.option("--baseline", "baseline_path", help="基线管理: 指定基线文件路径(save=保存, compare=对比)")
@click.option("--baseline-save", "baseline_save", is_flag=True, help="基线保存: 保存当前lint结果为基线快照")
@click.option(
    "--incremental",
    "incremental",
    is_flag=True,
    help="增量门禁: 与--baseline+--gate/--fail-on合用时, 门禁只计NEW findings(基线内已知的PRE-EXISTING放行) — 老仓库接入不被存量打回",
)
@click.option(
    "--new-from-rev",
    "new_from_rev",
    default=None,
    metavar="REV",
    help="git原生增量: 只lint <REV> 后有变更的模板文件(brownfield免基线) — 与--incremental互斥",
)
@click.option(
    "--baseline-from",
    "baseline_from_ref",
    default=None,
    metavar="REF",
    help="基线防伪造: 与--incremental合用时, 从git <REF>读--baseline文件内容 (REF由operator/CI提供, PR作者无法篡改base分支基线; path可仓库根相对或CWD相对, 自动解析)",
)
@click.option("--suggest", "suggest_mode", is_flag=True, help="修复建议: 智能推荐修复方案(按优先级排序)")
@click.option(
    "--fix-hint",
    "fix_hint",
    is_flag=True,
    help="每个 finding 下输出'修复:'提示行(数据=规则自带 remediation, 默认 off 不动 gate 输出契约)",
)
@click.option("--json-diff", "json_diff_path", help="结构化对比: 输出JSON格式diff到指定路径(需配合--baseline)")
@click.option("--explain", "explain_mode", is_flag=True, help="交互式解释: 每个finding的详细说明+OWASP参考+修复方案")
@click.option("--export-lcov", "export_lcov_path", help="覆盖率导出: 输出lcov格式规则覆盖率到指定路径")
@click.option("--resume", is_flag=True, help="恢复模式: 从上次SIGINT中断处继续(参考pytest --lf)")
@click.option("--parallel", "parallel", default=0, type=int, help="并行lint线程数(0=串行; 多文件目录建议4)")
@click.option(
    "--trace-json",
    "trace_json_path",
    help="Trace导出: 将本次执行的OTel trace写入指定路径(JSON/OTLP兼容, 供Langfuse/Jaeger消费)",
)
@click.option("--rules", "rules_filter", help="规则过滤: 仅运行指定规则(逗号分隔, 支持前缀: P161或P16=P16x族)")
@click.option("--ignore-rules", "ignore_rules_filter", help="规则过滤: 忽略指定规则(逗号分隔, 支持前缀)")
@click.option(
    "--stdio",
    "stdio_mode",
    is_flag=True,
    help="常驻 stdio 协议 server(行JSON请求/响应, 编辑器bridge用) — 忽略其他选项, 见 docs/stdio-protocol.md",
)
@click.option(
    "--inline",
    "inline_mode",
    is_flag=True,
    help="从 Python/TS 源码静态抽取内嵌 prompt(字符串字面量)再 lint — 裁决层复用规则引擎, 纯 stdlib",
)
@click.option(
    "--target-model",
    "target_model",
    default=None,
    help="声明部署目标模型(如 claude/gpt-4o/qwen) — prompt 绑定到其他厂商品牌时 P262 升级为 HIGH",
)
def lint(
    paths: tuple[str, ...],
    target: str | None,
    config_path: str | None,
    fmt: str,
    fix: bool,
    dry_run: bool,
    interactive: bool,
    output: str | None,
    gate: bool,
    fail_on: str | None,
    multimodal: bool,
    color_theme: str,
    html_report: bool,
    changed_only: bool,
    cache_dir: str | None,
    tui_mode: bool,
    watch: bool,
    ci_mode: bool,
    show_diff: bool,
    profile_mode: bool,
    owasp_report: bool,
    rules_search: str | None,
    ignore_file: str | None,
    statistics_mode: bool,
    baseline_path: str | None,
    baseline_save: bool,
    incremental: bool,
    new_from_rev: str | None,
    baseline_from_ref: str | None,
    suggest_mode: bool,
    json_diff_path: str | None,
    explain_mode: bool,
    export_lcov_path: str | None,
    trace_json_path: str | None = None,
    resume: bool = False,
    parallel: int = 0,
    fail_on_waiver: bool = False,
    rules_filter: str | None = None,
    ignore_rules_filter: str | None = None,
    stdio_mode: bool = False,
    inline_mode: bool = False,
    target_model: str | None = None,
    fix_hint: bool = False,
    advisory: bool = False,
) -> None:
    """Prompt Linter：静态检查提示词质量"""
    _lint_start = time.time()  # P3-16: summary digest 耗时
    if stdio_mode:
        if paths:
            click.echo("错误: --stdio 协议模式不接受位置文件参数(协议内传 text)", err=True)
            sys.exit(2)
        from ai_prompt_toolkit.cli.stdio_server import run_stdio_server

        run_stdio_server()
        return
    # P1-02 (R388): 位置文件参数(paths)与既有文件选择器互斥二选一(防歧义显式契约)
    if paths and (target or inline_mode or changed_only or new_from_rev):
        click.echo(
            "错误: 位置文件参数与 -t/--target、--inline、--changed、--new-from-rev 互斥(文件选择器二选一)",
            err=True,
        )
        sys.exit(2)
    if not target and not paths:
        click.echo("错误: 需要 --target/-t、位置文件参数(或 --stdio 模式)", err=True)
        sys.exit(2)
    if paths:
        # 路径模式: target 降级为展示标签(baseline/HTML/diff 元数据面),
        # 文件发现走 discover_templates_multi(paths) — no-paths 路径逐字节零变化
        target = paths[0] if len(paths) == 1 else f"{len(paths)} 个位置文件"
    assert target is not None  # P1-02 契约: 上方校验后 -t/位置参数二选一必有目标（mypy 收窄锚, 棘轮基线=0 不抬）
    # 管道 stdin 面（05 §5 回归护栏）：`echo "text" | prompt-cli lint -t -`
    # 把 `-` 落临时文件再走统一发现路径 — 与 --inline 目录发现正交(inline 不接 stdin)
    if target == "-":
        import os as _os
        import tempfile as _tempfile

        _stdin_text = sys.stdin.read()
        _stdin_fd, _stdin_name = _tempfile.mkstemp(suffix=".prompt", prefix="promptcli-stdin-")
        with _os.fdopen(_stdin_fd, "w", encoding="utf-8") as _stdin_file:
            _stdin_file.write(_stdin_text)
        target = _stdin_name
        _stdin_tmp_path = Path(_stdin_name)  # 函数退出前清理

        def _cleanup_stdin_tmp() -> None:
            _stdin_tmp_path.unlink(missing_ok=True)

        import atexit as _atexit

        _atexit.register(_cleanup_stdin_tmp)
    from ai_prompt_toolkit.cli_helpers import (
        determine_exit_code,
        discover_templates,
        discover_templates_multi,
        discover_templates_with_ignore,
        empty_state_tip,
        git_changed_since_rev,
        load_promptignore,
        write_report,
    )
    from ai_prompt_toolkit.linter.linter import PromptLinter

    lint_cfg = None
    if config_path:
        from ai_prompt_toolkit.linter.lint_config import load_lint_config

        lint_cfg = load_lint_config(config_path)
        if lint_cfg.include_categories or lint_cfg.exclude_categories:
            click.echo(f"配置: categories=include{lint_cfg.include_categories}/exclude{lint_cfg.exclude_categories}")
        if lint_cfg.include_rules or lint_cfg.exclude_rules:
            click.echo(f"配置: rules=include{lint_cfg.include_rules}/exclude{lint_cfg.exclude_rules}")
    elif not config_path:
        # P2-03: 项目级 TOML 配置优先(promptlint.toml / pyproject [tool.promptlint],
        # 向上查找 ruff 惯例); 未命中再走既有 YAML rc 链(向后兼容)
        from ai_prompt_toolkit.linter.project_config import find_project_config, load_project_config

        _pc = find_project_config()
        if _pc is not None:
            lint_cfg = load_project_config(_pc)
            _pc_parts = []
            if lint_cfg.include_rules or lint_cfg.exclude_rules:
                _pc_parts.append(f"rules=include{lint_cfg.include_rules}/exclude{lint_cfg.exclude_rules}")
            if lint_cfg.severity_overrides:
                _pc_parts.append(f"severity覆盖{len(lint_cfg.severity_overrides)}条")
            if lint_cfg.waivers:
                _pc_parts.append(f"全局waiver{len(lint_cfg.waivers)}条")
            click.echo(f"项目配置: {_pc}" + (f" ({', '.join(_pc_parts)})" if _pc_parts else ""))
        else:
            for candidate in [".lint-rc.yml", ".lint-rc.yaml", ".prompt-toolkit.yml", ".prompt-toolkit.yaml"]:
                if Path(candidate).exists():
                    from ai_prompt_toolkit.linter.lint_config import load_lint_config

                    lint_cfg = load_lint_config(candidate)
                    click.echo(f"自动发现配置: {candidate}")
                    break

    templates: list[Any]
    if inline_mode:
        from ai_prompt_toolkit.linter.inline_prompt import collect_inline_prompts

        ignore_pats = load_promptignore(Path(target)) if Path(target).is_dir() else []
        inline_templates = collect_inline_prompts(target, ignore_pats)
        if not inline_templates:
            click.echo(
                "P1-15 内嵌抽取: 未在目标 Python 源码中发现内嵌 prompt 字符串"
                "（信号=SDK调用实参/prompt键字典/prompt命名变量赋值; 均要求纯字符串字面量）"
            )
            sys.exit(0)
        click.echo(f"P1-15 内嵌抽取: 发现 {len(inline_templates)} 个内嵌 prompt（来源 .py/.ts/.tsx 源码）")
        for it in inline_templates:
            click.echo(f"  · {it.source}:{it.line} [{it.origin}] {len(it.text)}字符")
        templates = list(inline_templates)
    else:
        templates = (
            discover_templates_multi(paths)
            if paths
            else (
                discover_templates_with_ignore(target, ignore_file)
                if ignore_file or Path(target).is_dir()
                else discover_templates(target)
            )
        )

    # P2-17: git 原生增量 — <rev> 后有变更的模板才进门禁面(brownfield 免基线)。
    # 与 --incremental(基线面)互斥: 两增量语义叠加=行为不可预测, 显式报错。
    # 语义边界(诚实声明): 只覆盖 tracked 且相对 rev 变更的文件 — untracked
    # 新文件不在 git diff 内, 不覆盖(对变更负责的设计语义)。
    if new_from_rev:
        if incremental:
            click.echo("错误: --new-from-rev 与 --incremental 互斥(两套增量语义, 选其一)", err=True)
            sys.exit(2)
        _changed_tpls = git_changed_since_rev(new_from_rev, base_dir=target)
        if _changed_tpls is None:
            click.echo(
                f"错误: --new-from-rev 失败 — 非 git 仓库或 rev 不存在: {new_from_rev}",
                err=True,
            )
            sys.exit(2)
        _changed_set = {str(p) for p in _changed_tpls}
        _total_before = len(templates)
        templates = [t for t in templates if str(t) in _changed_set]
        click.echo(
            f"── git 原生增量 ──\n"
            f"  rev: {new_from_rev} | git 变更模板: {len(_changed_tpls)} | "
            f"门禁面 = {len(templates)}/{_total_before} 个(仅 rev 后变更, 未变更/未跟踪文件跳过)"
        )
    # P3-20: --baseline-from 语义绑定增量门禁面(防伪造只对 --incremental 的裁决有意义)
    if baseline_from_ref and not incremental:
        click.echo("错误: --baseline-from 需配合 --incremental 使用(防伪造语义绑定增量门禁面)", err=True)
        sys.exit(2)
    if not templates:
        if new_from_rev:
            click.echo(f"--new-from-rev {new_from_rev}: 无变更的 prompt 模板 — 门禁面为空, PASS")
            sys.exit(0)
        click.echo(empty_state_tip("lint"))
        sys.exit(0)

    # R177: 恢复R71的--resume功能(模块化重构时曾随inline死代码丢失)
    _completed_before: list[str] = []
    if resume:
        from ai_prompt_toolkit.resume_state import load_progress

        saved = load_progress("lint")
        if saved:
            _completed_before = saved.get("completed_files", [])
            templates = [t for t in templates if str(t) not in set(_completed_before)]
            click.echo(f"恢复进度: 已完成 {len(_completed_before)} 个文件, 剩余 {len(templates)} 个")
        else:
            click.echo("无已保存的进度, 从头开始")
    if resume and not templates:
        from ai_prompt_toolkit.resume_state import clear_progress

        try:
            clear_progress("lint")
        except Exception:
            pass
        click.echo("全部文件已完成, 无待处理项")

    if changed_only:
        import subprocess as _sp

        try:
            _r = _sp.run(
                ["git", "diff", "--name-only", "--diff-filter=ACMR"],
                capture_output=True,
                text=True,
                cwd=Path(target).parent if Path(target).is_file() else target,
            )
            _changed_files = set(_r.stdout.strip().split("\n")) if _r.stdout.strip() else set()
            _r2 = _sp.run(
                ["git", "ls-files", "--others", "--exclude-standard"],
                capture_output=True,
                text=True,
                cwd=Path(target).parent if Path(target).is_file() else target,
            )
            _untracked = set(_r2.stdout.strip().split("\n")) if _r2.stdout.strip() else set()
            _git_changed = _changed_files | _untracked
            _git_changed = {f for f in _git_changed if f.endswith((".md", ".txt", ".prompt", ".yaml", ".yml"))}
            if _git_changed:
                templates = [t for t in templates if t.name in _git_changed or str(t) in _git_changed]
                click.echo(f"增量模式: 检查 {len(templates)} 个变更文件(git diff)")
            else:
                click.echo("增量模式: 无变更文件, 跳过lint")
                sys.exit(0)
        except Exception:
            click.echo("增量模式: git不可用, 回退到全量检查", err=True)

    _cache_dir_path = Path(cache_dir) if cache_dir else Path(".prompt-toolkit-cache")
    _cache_dir_path.mkdir(exist_ok=True)

    # R213-P1-7: CLI直接规则过滤(前缀支持; 与YAML配置include_rules/exclude_rules取交集叠加)
    from ai_prompt_toolkit.cli_helpers import expand_rule_ids

    cli_rules = expand_rule_ids(rules_filter) if rules_filter else None
    cli_ignore = expand_rule_ids(ignore_rules_filter) if ignore_rules_filter else None
    if cli_rules:
        shown = ",".join(cli_rules[:5]) + ("..." if len(cli_rules) > 5 else "")
        click.echo(f"规则过滤: 仅运行 {len(cli_rules)} 条规则 ({shown})")
    if cli_ignore:
        click.echo(f"规则过滤: 忽略 {len(cli_ignore)} 条规则")
    linter = PromptLinter(rules=cli_rules, exclude=cli_ignore)
    from ai_prompt_toolkit.linter.otel_tracer import get_tracer

    tracer = get_tracer()  # 默认Noop零开销; PROMPT_TOOLKIT_TRACING=memory启用
    if html_report:
        fmt = "html"
    _theme_name = _resolve_theme_name(color_theme)
    # R196: 显式标注消除dict[str, object].findings误报(all_results实为LintResult列表)
    all_results: list[LintResult] = []
    total_findings = 0
    total_score = 0.0

    try:
        from rich.console import Console
        from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn

        _has_rich = True
        console = Console(theme=_build_color_theme(_theme_name))
    except ImportError:
        _has_rich = False

    # R187: --parallel并行预计算(实测线程池4对50文件1.87x); 交互/修复/干跑强制串行
    # R200: 值类型LintResult — 原object过严致else分支标注报错
    parallel_results: dict[str, LintResult] | None = None
    if parallel > 0 and not interactive and not dry_run and not fix and not watch and len(templates) > 1:
        from concurrent.futures import ThreadPoolExecutor

        def _lint_one(tpl: Path) -> LintResult:
            _t = read_prompt_text(tpl)
            return linter.lint(
                tpl.name,
                _t,
                template_type=_detect_template_type(_t),
                lint_config=lint_cfg,
                target_model=target_model,
            )

        with ThreadPoolExecutor(max_workers=parallel) as _ex:
            parallel_results = dict(zip([str(t) for t in templates], _ex.map(_lint_one, templates)))

    # R360-F6: 机器格式(json/summary)stdout 纯净性——rich 进度条终态渲染会
    # 污染 stdout(VSCode 扩展/CI 解析 JSON 直接失败, 实测复现)。832 行
    # "Lint完成"摘要已对 json/summary 豁免, 本处进度条同口径豁免。
    if _has_rich and fmt not in NO_DECORATION_FORMATS:
        from ai_prompt_toolkit.cli_helpers import friendly_progress_label

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Lint检查中...", total=len(templates))
            for i, tpl_path in enumerate(templates, 1):
                text = read_prompt_text(tpl_path)
                template_type = _detect_template_type(text)
                # R199: 改名防与else分支result重定义
                lint_res = linter.lint(
                    tpl_path.name,
                    text,
                    fix=fix or interactive or dry_run,
                    template_type=template_type,
                    lint_config=lint_cfg,
                    target_model=target_model,
                )
                # R359-E1: --fix 回写（修复结果必须到用户文件; stdin 临时文件回写=无害
                # no-op, 函数退出即清理）
                if (fix or interactive) and not dry_run and lint_res.fixed_text is not None:
                    try:
                        tpl_path.write_text(lint_res.fixed_text, encoding="utf-8")
                        click.echo(f"  [FIX] {tpl_path.name}: {len(lint_res.fixed_findings)}处已修复, 已写回文件")
                    except OSError as _fix_e:
                        click.echo(f"warning: {tpl_path.name} 修复结果写回失败(未保存): {_fix_e}", err=True)
                if dry_run and lint_res.auto_fixed:
                    click.echo(f"  [DRY-RUN] {tpl_path.name}: {len(lint_res.fixed_findings)}处可修复(未实际修改)")
                    for ff in lint_res.fixed_findings:
                        click.echo(f"    预览: {ff.rule_id}: {ff.description}")
                elif interactive and lint_res.auto_fixed:
                    # R200: LintResult真实字段为fixed_findings(无fixes_applied)
                    for fix_f in lint_res.fixed_findings:
                        click.echo(f"  修复: {fix_f.rule_id}: {fix_f.description}")
                        if not click.confirm("  应用此修复?", default=True):
                            pass
                tracer.trace_lint(tpl_path.name, len(lint_res.findings), float(lint_res.score), lint_res.lint_time_ms)
                all_results.append(lint_res)
                total_findings += lint_res.failed_count
                total_score += lint_res.score
                progress.update(task, description=friendly_progress_label("lint", i, len(templates)))
                progress.advance(task)
    else:
        for tpl_path in templates:
            text = read_prompt_text(tpl_path)
            template_type = _detect_template_type(text)
            _pre = parallel_results.get(str(tpl_path)) if parallel_results else None
            # R197: 并行分支_pre类型与lint()返回一致(LintResult), 三元后统一
            result: LintResult = (
                _pre
                if _pre is not None
                else linter.lint(
                    tpl_path.name,
                    text,
                    fix=fix or dry_run,
                    template_type=template_type,
                    lint_config=lint_cfg,
                    target_model=target_model,
                )
            )
            # R359-E1: --fix 回写（同上一分支）
            if fix and not dry_run and result.fixed_text is not None:
                try:
                    tpl_path.write_text(result.fixed_text, encoding="utf-8")
                    click.echo(f"  [FIX] {tpl_path.name}: {len(result.fixed_findings)}处已修复, 已写回文件")
                except OSError as _fix_e:
                    click.echo(f"warning: {tpl_path.name} 修复结果写回失败(未保存): {_fix_e}", err=True)
            if dry_run and result.auto_fixed:
                click.echo(f"  [DRY-RUN] {tpl_path.name}: {len(result.fixed_findings)}处可修复(未实际修改)")
            tracer.trace_lint(tpl_path.name, len(result.findings), float(result.score), result.lint_time_ms)
            all_results.append(result)
            total_findings += result.failed_count
            total_score += result.score

    if resume:
        from ai_prompt_toolkit.resume_state import clear_progress, save_progress

        save_progress("lint", [], _completed_before + [str(t) for t in templates], [])
        try:
            clear_progress("lint")
        except Exception:
            pass

    if trace_json_path:
        _write_trace_json(tracer, Path(trace_json_path))
        click.echo(f"Trace: {trace_json_path}")

    mm_findings_total: list[Finding] = []
    if multimodal:
        from ai_prompt_toolkit.linter.multimodal import check_multimodal_prompt

        for i, tpl_path in enumerate(templates):
            text = read_prompt_text(tpl_path)
            mm_findings = check_multimodal_prompt(text)
            if mm_findings:
                mm_findings_total.extend(mm_findings)
                all_results[i].findings.extend(mm_findings)
                total_findings += len(mm_findings)

    # avg_score须在ci_mode/tui_mode引用前计算(修复: 原先在引用之后赋值, --ci模式必NameError)
    avg_score = total_score / max(len(all_results), 1)
    # R184: 并行采样扣分制质量分(score v2 RFC方案C)
    avg_quality = sum(r.quality_score for r in all_results) / max(len(all_results), 1)

    # R382 P4-05: 4 路输出统一走适配器(中性 view, 内核不再持有格式分支渲染逻辑)
    _eff_fail_on = fail_on or (lint_cfg.fail_on if lint_cfg is not None else None)
    _view = LintOutputView(
        results=all_results,
        target=target,
        templates=templates,
        total_files=len(templates),
        total_findings=total_findings,
        average_score=avg_score,
        exit_code=_preview_exit_code(all_results, _eff_fail_on, gate, avg_score=avg_score),
        path_map=_build_sarif_path_map(templates),
        fix_hint=fix_hint,
        advisory=advisory,
        # R400-IMP-10: 输入哈希表(SARIF 裁决指纹原料; 键=结果 template_id)
        input_hashes=hash_file_map((r.template_id, t) for r, t in zip(all_results, templates)),
    )

    if ci_mode:
        click.echo(f"files={len(templates)} findings={total_findings} score={avg_score:.1f}")
        if total_findings == 0:
            click.echo("PASS")
        else:
            click.echo("FAIL")
    elif tui_mode:
        from ai_prompt_toolkit.tui_browser import render_interactive_results

        render_interactive_results(all_results, avg_score, total_findings, len(templates))
    elif fmt == "summary":
        # P3-16: CI UX digest — 红/绿两态 digest(top rules/耗时/退出码三要素首行)。
        # R382: 渲染迁 MarkdownSummaryAdapter; 这里只注入墙钟(确定性楔子契约: 墙钟在
        # 契约外, 渲染函数本身纯)并处理 GITHUB_STEP_SUMMARY 副作用。
        _view.elapsed_s = time.time() - _lint_start
        _md = cast("str", get_adapter("summary").render(_view))
        click.echo(_md)
        # GITHUB_STEP_SUMMARY: GH Actions 原生 env — 存在时写文件(不进 stdout 协议面),
        # 不存在时零副作用(本地/其他 CI 完全不受影响)
        _gh_sum = os.environ.get("GITHUB_STEP_SUMMARY")
        if _gh_sum:
            try:
                _sum_path = Path(_gh_sum)
                if _sum_path.exists():
                    _sum_path.write_text(_sum_path.read_text(encoding="utf-8") + _md, encoding="utf-8")
                else:
                    _sum_path.write_text(_md, encoding="utf-8")
            except OSError as e:
                click.echo(f"warning: GITHUB_STEP_SUMMARY 写入失败(已忽略): {e}", err=True)
        # summary 面自带三要素 digest — 不 return: 必须继续走 fail-on/gate 正式裁决
        # (return 会绕过 sys.exit 门禁=协议破坏); 装饰面由下方 fmt != "summary" 排除
    elif fmt == "json":
        # R360-F6: json 落 stdout(此前 json 无 stdout 分支——扩展/CI 解析stdout
        # 只能拿到进度条+摘要=机器通道名存实亡, node spawn 实测复现)。
        # R382: 结构与 --output 报告同源走 JsonAdapter(build_lint_report 单一真源);
        # stdout 纯净性由 tests/test_r360_json_stdout_purity.py 钉死。
        # R393: 有 --output 时产物只落盘（stdout 空）—— 契约: stdout = 产物本体唯一载体
        # (此前 json 不管有无 -o 都 echo, 同一报告在两处出现, 管道/落盘语义二义)。
        if not output:
            click.echo(cast("str", get_adapter("json").render(_view)))
    elif fmt == "sarif":
        # R393: SARIF 与 json/gitlab 同口径 —— 无 --output 时 stdout 即报告体。
        # 此前 fmt 链没有 sarif 分支: `lint --format sarif`(不带 -o) 什么都不产出,
        # stdout 只剩进度条+摘要(机器通道名存实亡, 与 agent-lint/scan 不一致)。
        if not output:
            click.echo(cast("str", get_adapter("sarif").render(_view)))
    elif fmt == "github":
        # R390: GitHub Actions 行内注解 — 必须逐行走 stdout, runner 才解释
        for _line in cast("list[str]", get_adapter("github").render(_view)):
            click.echo(_line)
    elif fmt == "gitlab":
        # R390: GitLab Code Quality — 有 --output 时只落盘(见下方 output 分支),
        # 避免大 JSON 噪音; 无 output 时 stdout 即报告体(管道可直接消费)
        if not output:
            click.echo(cast("str", get_adapter("gitlab").render(_view)))
    elif fmt == "gitlab-sast":
        # R399: GitLab SAST 报告(gl-sast-report.json) — 与 gitlab 同口径:
        # 无 output 时 stdout 即报告体, 有 --output 时只落盘
        if not output:
            click.echo(cast("str", get_adapter("gitlab-sast").render(_view)))
    elif fmt == "cli":
        # R382: finding 逐行渲染迁 CliTextAdapter(含 P5-01 fix hint); 调用方只负责
        # echo 与下方 deprecation 提示(stderr 面编排不属格式渲染)。
        for _line in cast("list[str]", get_adapter("cli").render(_view)):
            click.echo(_line)

        # R233-P2-01: deprecation 迁移提示 — stderr 面(协议/机器通道 stdout 神圣,
        # --json/--stdio/ci_mode 一律不出现此提示); deprecate 不改裁决, 只加信号
        if not ci_mode:
            from ai_prompt_toolkit.linter.rules import get_rule

            # R233: 循环变量避用 r — 本函数后文 r 绑定 dict(规则搜索/回归),
            # 复用 r 会改变 mypy 首次类型推断致 6 处既有误报(R196 同族问题)
            _deprecated_seen: set[str] = set()
            for lint_res in all_results:
                for f in lint_res.findings:
                    _rule = get_rule(f.rule_id)
                    if _rule and _rule.status == "deprecated" and f.rule_id not in _deprecated_seen:
                        _deprecated_seen.add(f.rule_id)
                        click.echo(
                            f"⚠ [{f.rule_id}] 已弃用(v{_rule.deprecated_since} 起, 计划 v{_rule.removal_version} 摘除)"
                            f" — 裁决不变, 请按 {f.rule_id} 修复建议迁移",
                            err=True,
                        )

    if fmt not in NO_DECORATION_FORMATS:  # R360-F6/R393: 机器通道与 summary 摘要不入 stdout
        click.echo(
            f"\nLint完成 | 文件: {len(templates)} | 平均分: {avg_score:.1f}/100 | 问题: {total_findings} | 质量分: {avg_quality:.1f}"
        )

    # R212-8: lint时成本预估(INFO级, 不产生finding不进门禁) — 成本是用户第一直觉
    # 指标。复用 token_analyzer×pricing(零新依赖), 按原始prompt文本估token×
    # 默认模型定价, 投影1k/1M调用两档; 定价数据缺失时优雅降级(仅显示token数)。
    if not ci_mode and not tui_mode and fmt not in NO_DECORATION_FORMATS and templates:
        from ai_prompt_toolkit.linter.token_analyzer import analyze_prompt_tokens
        from ai_prompt_toolkit.pricing import get_catalog

        _n_tok = 0
        _sum_call = 0.0
        _count = 0
        for _tpl in templates:
            try:
                _t = _tpl.read_text(encoding="utf-8")
            except OSError:
                continue
            _est = analyze_prompt_tokens(_t, "default").estimate
            _n_tok += _est.estimated_tokens
            _sum_call += _est.estimated_input_cost_usd + _est.estimated_output_cost_usd
            _count += 1
        if _count > 0:
            # 单文件: 该prompt单次成本; 多文件: 取均值(代表性单次调用成本)
            _avg_tok = _n_tok // _count
            _per_call = _sum_call / _count
            _model_price = get_catalog().get_or_default("default")
            if _model_price.input_cost_per_token > 0 or _model_price.output_cost_per_token > 0:
                click.echo(
                    f"成本预估 | ~{_avg_tok} tokens | "
                    f"~${_per_call:.4f}/call | ~${_per_call * 1000:,.2f}/1k次 | ~${_per_call * 1_000_000:,.0f}/1M次"
                )
            else:
                click.echo(f"成本预估 | ~{_avg_tok} tokens (定价数据缺失, 未计价)")

    # D3: 无高危发现时的下一步引导(CI模式已有PASS输出, 不重复; medium/info仍列出)
    has_blocking = any(
        getattr(f.severity, "value", str(f.severity)) in ("high", "critical") for r in all_results for f in r.findings
    )
    if not has_blocking and not ci_mode and fmt not in NO_DECORATION_FORMATS:  # R360-F6/R393
        from ai_prompt_toolkit.cli_helpers import clean_result_next_steps

        click.echo(clean_result_next_steps(avg_score, len(templates)))

    if profile_mode:
        from ai_prompt_toolkit.linter.rules import run_all_checks_profiled

        click.echo("\n── 性能分析 (Profile) ──")
        sample_text = templates[0].read_text(encoding="utf-8") if templates else ""
        if sample_text:
            _, profile_data = run_all_checks_profiled(sample_text)
            total_ms = sum(p["elapsed_ms"] for p in profile_data)
            top10 = sorted(profile_data, key=lambda p: p["elapsed_ms"], reverse=True)[:10]
            click.echo(f"  总耗时: {total_ms:.1f}ms | 规则数: {len(profile_data)} | Top10慢规则:")
            for p in top10:
                click.echo(f"    {p['checker']}: {p['elapsed_ms']:.3f}ms (findings={p['findings']})")

    if owasp_report:
        from ai_prompt_toolkit.linter.owasp_mapping import generate_owasp_report

        click.echo(generate_owasp_report())

    if rules_search:
        from ai_prompt_toolkit.linter.rules import search_rules

        results = search_rules(rules_search)
        click.echo(f"\n── 规则搜索: '{rules_search}' ({len(results)}条结果) ──")
        for r in results:
            owasp_str = ",".join(r["owasp_refs"]) if r["owasp_refs"] else ""
            click.echo(
                f"  {r['rule_id']}: {r['name']} [{r['category']}] {r['severity']} {'OWASP:' + owasp_str if owasp_str else ''}"
            )
            click.echo(f"    {r['description']}")

    if statistics_mode:
        from typing import Any as _Any

        from ai_prompt_toolkit.linter.rules import compute_rule_statistics

        all_findings_flat = []
        # R196: 循环变量改名避免与上方search_rules的dict循环变量r同名(mypy沿用首次推断)
        for lint_res in all_results:
            all_findings_flat.extend(lint_res.findings)
        stats: dict[str, _Any] = compute_rule_statistics(all_findings_flat)
        click.echo("\n── 规则命中率统计 ──")
        click.echo(f"  总命中: {stats['total_findings']} | 涉及规则: {stats['unique_rules']}")
        if stats["by_category"]:
            click.echo(f"  按类别: {', '.join(f'{k}={v}' for k, v in stats['by_category'].items())}")
        if stats["by_severity"]:
            click.echo(f"  按严重度: {', '.join(f'{k}={v}' for k, v in stats['by_severity'].items())}")
        click.echo(f"  {'规则ID':<8} {'命中':>5} {'占比':>8} {'名称'}")
        click.echo(f"  {'─' * 8} {'─' * 5} {'─' * 8} {'─' * 30}")
        for rs in stats["rules"]:
            click.echo(f"  {rs['rule_id']:<8} {rs['hit_count']:>5} {rs['hit_rate']:>7.1f}% {rs['name']}")

    if baseline_save and not baseline_path:
        baseline_path = ".baseline.json"  # R186: 单独--baseline-save用默认路径(修复静默无效)
    # P3-20: 基线防伪造 — ref 基线提前加载: 对比展示面(下方)与增量裁决面(更下方)
    # 同一真源(单次 git 调用 + 单次解析 + 单次分歧告警); 工作树文件仅用于分歧
    # 告警(检测面, 不改裁决); ref 模式下损坏的工作树基线不影响本次运行
    _ref_baseline: BaselineSnapshot | None = None
    if baseline_from_ref and incremental and baseline_path:
        from ai_prompt_toolkit.cli_helpers import git_show_at_ref
        from ai_prompt_toolkit.linter.baseline import load_baseline_text

        _ref_baseline_text = git_show_at_ref(baseline_from_ref, str(Path(baseline_path)))
        if _ref_baseline_text is None:
            click.echo(
                f"错误: 无法从 git ref 读取基线 — git show {baseline_from_ref}:{baseline_path} "
                "(非 git 仓库 / ref 不存在 / 该 ref 上无此路径 / 路径在仓库外)",
                err=True,
            )
            sys.exit(2)
        try:
            _ref_baseline = load_baseline_text(_ref_baseline_text)
        except (json.JSONDecodeError, TypeError, ValueError, KeyError) as _e:
            click.echo(f"错误: git ref 上的基线 JSON 非法 ({baseline_from_ref}:{baseline_path}): {_e}", err=True)
            sys.exit(2)
        _bp_ref = Path(baseline_path)
        if _bp_ref.exists():
            try:
                _wt_text = _bp_ref.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                _wt_text = None
            if _wt_text is not None and _wt_text != _ref_baseline_text:
                click.echo(
                    f"  ⚠️ 基线防伪造: 工作树基线 {_bp_ref} 与 {baseline_from_ref} 不一致 — "
                    f"本次裁决使用 {baseline_from_ref} 版本 (PR 内改动基线不影响本门禁; "
                    "基线重存需独立 commit+理由)",
                    err=True,
                )
    if baseline_path:
        from ai_prompt_toolkit.linter.baseline import compare_baseline, finding_key, load_baseline, save_baseline

        all_findings_for_baseline = []
        for lint_res in all_results:
            for f in lint_res.findings:
                all_findings_for_baseline.append(
                    {
                        "rule_id": f.rule_id,
                        "description": f.description,
                        "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                    }
                )
        if baseline_save:
            save_baseline(all_findings_for_baseline, baseline_path, template_id=target, score=avg_score)
            click.echo(
                f"\n基线已保存: {baseline_path} (findings={len(all_findings_for_baseline)}, score={avg_score:.1f})"
            )
        else:
            bp = Path(baseline_path)
            if baseline_from_ref:
                # P3-20: ref 模式对比展示面与裁决面同一真源(工作树文件不参与对比;
                # 分歧告警已在预加载点发出)
                baseline = _ref_baseline
            elif bp.exists():
                try:
                    baseline = load_baseline(baseline_path)
                except (json.JSONDecodeError, TypeError, ValueError, KeyError) as _e:
                    click.echo(
                        f"错误: 基线 JSON 非法 ({bp}): {_e} (基线损坏, 需 --baseline-save 重存)",
                        err=True,
                    )
                    sys.exit(2)
            else:
                baseline = None
            if baseline is not None:
                diff = compare_baseline(all_findings_for_baseline, baseline)
                # R385-P2-07: SARIF 输出面消费同一 diff(新增集 → baselineState);
                # baseline_id 用固定类别(单 run, GitHub 按 id 归类同工具多 run)。
                _view.baseline_new_keys = {finding_key(f) for f in diff.new_findings}
                _view.baseline_id = "prompt-cli/lint"
                click.echo("\n── 基线对比 ──")
                click.echo(
                    f"  基线: {baseline.total_findings} (score={baseline.score:.1f}) | 当前: {diff.current_total} | Δ={diff.delta:+d}"
                )
                if diff.new_findings:
                    click.echo(
                        f"  新增({len(diff.new_findings)}): {', '.join(f['rule_id'] for f in diff.new_findings[:10])}"
                    )
                if diff.fixed_findings:
                    click.echo(
                        f"  修复({len(diff.fixed_findings)}): {', '.join(f['rule_id'] for f in diff.fixed_findings[:10])}"
                    )
                if diff.regressions:
                    reg_parts = []
                    for r in diff.regressions:
                        reg_parts.append(f"{r['rule_id']}(+{r['delta']})")
                    click.echo(f"  回归({len(diff.regressions)}): {', '.join(reg_parts)}")
                status = "⚠️ 回归" if diff.is_regression else "✅ 改善" if diff.delta < 0 else "➡️ 不变"
                click.echo(f"  状态: {status}")
            else:
                click.echo(f"\n基线文件不存在: {baseline_path} (使用--baseline-save先保存)")

    if json_diff_path and baseline_path:
        from ai_prompt_toolkit.linter.baseline import compare_baseline, load_baseline
        from ai_prompt_toolkit.linter.structured_diff import format_diff_json, generate_structured_diff

        bp = Path(baseline_path)
        if bp.exists():
            if baseline_from_ref and _ref_baseline is not None:
                baseline_obj = _ref_baseline  # P3-20: 与裁决面同一真源
            else:
                try:
                    baseline_obj = load_baseline(baseline_path)
                except (json.JSONDecodeError, TypeError, ValueError, KeyError) as _e:
                    click.echo(
                        f"错误: 基线 JSON 非法 ({bp}): {_e} (基线损坏, 需 --baseline-save 重存)",
                        err=True,
                    )
                    sys.exit(2)
            all_f_for_diff = []
            # R196: 循环变量改名 — 避免与上方dict循环变量r同名被mypy沿用推断
            for lint_res in all_results:
                for f in lint_res.findings:
                    all_f_for_diff.append(
                        {
                            "rule_id": f.rule_id,
                            "description": f.description,
                            "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                        }
                    )
            diff_obj = compare_baseline(all_f_for_diff, baseline_obj)
            structured = generate_structured_diff(diff_obj, baseline_obj, all_f_for_diff, target=target)
            Path(json_diff_path).write_text(format_diff_json(structured), encoding="utf-8")
            click.echo(f"JSON diff已输出: {json_diff_path} (verdict={structured['verdict']})")

    if suggest_mode:
        from ai_prompt_toolkit.linter.suggest import generate_suggestions

        all_findings_for_suggest = []
        for lint_res in all_results:
            all_findings_for_suggest.extend(lint_res.findings)
        suggestions = generate_suggestions(all_findings_for_suggest)
        click.echo(f"\n── 修复建议 ({len(suggestions)}条, 按优先级排序) ──")
        for i, s in enumerate(suggestions, 1):
            click.echo(f"  {i}. [{s.severity.upper()}] {s.rule_id}: {s.rule_name}")
            click.echo(f"     影响: {s.estimated_impact} | 命中: {s.hit_count}次")
            click.echo(f"     修复: {s.remediation}")
            if s.action_steps:
                click.echo(f"     步骤: {' → '.join(s.action_steps[:3])}")

    if explain_mode:
        from ai_prompt_toolkit.linter.explain import explain_results, format_explanation

        all_findings_for_explain = []
        for lint_res in all_results:
            all_findings_for_explain.extend(lint_res.findings)
        explanations = explain_results(all_findings_for_explain)
        click.echo(f"\n── 详细解释 ({len(explanations)}条) ──")
        for expl in explanations:
            click.echo(format_explanation(expl))
            click.echo()

    if export_lcov_path:
        from ai_prompt_toolkit.linter.lcov_export import generate_coverage_summary, generate_lcov_report

        all_findings_for_lcov = []
        for lint_res in all_results:
            all_findings_for_lcov.extend(lint_res.findings)
        lcov_data = generate_lcov_report(all_findings_for_lcov)
        Path(export_lcov_path).write_text(lcov_data, encoding="utf-8")
        summary = generate_coverage_summary(all_findings_for_lcov)
        click.echo(
            f"\nlcov覆盖率: {summary['hit_rules']}/{summary['total_rules']} ({summary['coverage_pct']}%) → {export_lcov_path}"
        )

    if fix and any(r.auto_fixed for r in all_results):
        fixed = sum(len(r.fixed_findings) for r in all_results if r.auto_fixed)
        click.echo(f"自动修复: {fixed} 处")

    if show_diff and any(r.auto_fixed for r in all_results):
        import difflib

        for lint_res in all_results:
            if lint_res.auto_fixed and hasattr(lint_res, "original_text") and hasattr(lint_res, "fixed_text"):
                orig_lines = (lint_res.original_text or "").splitlines(keepends=True)
                fixed_lines = (lint_res.fixed_text or "").splitlines(keepends=True)
                diff_lines = difflib.unified_diff(
                    orig_lines, fixed_lines, fromfile="original", tofile="fixed", lineterm=""
                )
                for dl in diff_lines:
                    click.echo(dl)

    if output:
        # R382: 报告中性字典与 stdout(JSON) 同一真源(build_lint_report)
        report_data = build_lint_report(_view)
        # R393: `--format cli -o r.json` 此前 write_report 无 cli 分支 → 零字节,
        # 却仍提示"报告: ..."(虚标)。cli 是人读面, 落盘一律写结构化 JSON 报告。
        write_report(report_data, output, fmt="json" if fmt == "cli" else fmt)
        echo_status(f"报告: {output}", fmt)

    has_errors = any(r.has_errors for r in all_results)

    if fail_on_waiver:
        # R213-P0-2: waiver审计门禁 — 任何豁免实际生效即FAIL(严格CI禁新增豁免)
        total_waived = sum(r.waived_finding_count for r in all_results)
        waived_files = [r.template_id for r in all_results if r.waived_finding_count > 0]
        if total_waived:
            shown = ", ".join(waived_files[:10]) + ("…" if len(waived_files) > 10 else "")
            click.echo(
                f"Waiver门禁: ❌ FAIL | {len(waived_files)}个文件豁免生效, 共压制{total_waived}条finding: {shown}"
            )
            sys.exit(2)
        click.echo("Waiver门禁: ✅ PASS | 0个豁免生效")

    # R224-P1-2: 增量门禁 — --incremental 与 --baseline 合用时, 把 --gate/--fail-on
    # 的判定面过滤为仅 NEW findings(不在基线快照内), 存量PRE-EXISTING放行,
    # 解决老仓库接入被500条存量打回的采用死结。复用compare_baseline, 无新模块。
    _incremental_new_keys: set[str] | None = None
    if incremental:
        if not baseline_path:
            click.echo("错误: --incremental 需配合 --baseline <path>(基线文件)使用", err=True)
            sys.exit(2)
        from ai_prompt_toolkit.linter.baseline import compare_baseline, finding_key, load_baseline

        _bp = Path(baseline_path)
        if baseline_from_ref:
            # P3-20: 基线防伪造 — ref 内容已在预加载点加载解析(与对比展示面同一
            # 真源, 单次 git 调用; 分歧告警已在预加载点发出, 工作树文件不参与裁决)
            if _ref_baseline is None:
                click.echo("错误: 基线加载失败(内部状态异常)", err=True)
                sys.exit(2)
            _base = _ref_baseline
        else:
            if not _bp.exists():
                click.echo(f"错误: 基线文件不存在 {_bp} (先 --baseline-save 保存)", err=True)
                sys.exit(2)
            try:
                _base = load_baseline(baseline_path)
            except (json.JSONDecodeError, TypeError, ValueError, KeyError) as _e:
                click.echo(
                    f"错误: 基线 JSON 非法 ({_bp}): {_e} (基线损坏, 需 --baseline-save 重存)",
                    err=True,
                )
                sys.exit(2)
        _all_f: list[dict[str, str]] = []
        for lint_res in all_results:
            for f in lint_res.findings:
                _all_f.append(
                    {
                        "rule_id": f.rule_id,
                        "description": f.description,
                        "severity": f.severity.value if hasattr(f.severity, "value") else str(f.severity),
                    }
                )
        _diff = compare_baseline(_all_f, _base)
        _incremental_new_keys = {finding_key(f) for f in _diff.new_findings}
        click.echo(
            f"── 增量门禁 ──\n"
            f"  基线: {_base.total_findings} | 当前: {_diff.current_total} | "
            f"新增: {len(_diff.new_findings)} | 已修复: {len(_diff.fixed_findings)}\n"
            f"  门禁判定面 = 仅 {len(_diff.new_findings)} 条 NEW findings (存量放行)"
        )
        # P3-15: 基线完整性告警(尺子可篡改=双基线数字不可信) — warning 不阻断,
        # 不改变退出码 0/1/2 契约(5 年不变量⑤); legacy 基线(无哈希字段)静默
        from ai_prompt_toolkit.linter.baseline import verify_baseline

        _bv = verify_baseline(baseline_path)
        if _bv["status"] == "tampered":
            click.echo(
                "  ⚠️ 基线完整性: findings 段与 content_sha256 不匹配 — "
                f"基线 {_bp} 可能被篡改(存储 {_bv['stored_sha256'][:12]}…/"
                f"重算 {_bv['recomputed_sha256'][:12]}…)。"
                "若为有意变更请 --baseline-save 重存(独立 commit+理由)",
                err=True,
            )
        elif _bv["status"] == "corrupt":
            click.echo(f"  ⚠️ 基线完整性: 基线文件 JSON 非法 {_bp}", err=True)

    # R331+R333: --fail-on PASS 裁决锁 — 判定面=该级别及以上 findings(增量面=仅 NEW), 低于阈值
    # 的 finding 不覆写。判定面 PASS 时, 函数末尾的全量退出路径会按 has_errors(含更低级) 重裁
    # 覆写该 PASS(exit 2), 违背 R203 契约(--fail-on <level> = level+ 有 finding 才 exit 2)。
    # 此处记录裁决, 报告落盘完成后直接 exit 0。--gate 面自裁(上方已 exit) 不触碰。
    # R331 只锁增量面; R333 扩展到非增量面(P3-21 相邻面, 更常用契约面)。
    _failon_pass = False
    # P2-03: 配置级 fail-on 兜底 — CLI 显式 --fail-on 优先, 未指定时用
    # promptlint.toml 的 fail_on(默认 high), 避免 CI 命令行长参数漂移
    if not fail_on and lint_cfg is not None:
        fail_on = lint_cfg.fail_on
        # R393: 裁决/提示行按 stdio 契约分流（机器格式→stderr, summary→抑制）
        echo_status(f"Fail-on门禁: 级别来自项目配置 ({fail_on})", fmt)
    if fail_on:
        # R203: 显式级别门禁 — fail-on critical/high/medium, 该级别及以上有finding即FAIL(退出码2)
        _level_rank = {"critical": 0, "high": 1, "medium": 2}
        _threshold = _level_rank[fail_on]
        _failing = 0
        for lint_res in all_results:
            for f in lint_res.findings:
                if _incremental_new_keys is not None:
                    if f"{f.rule_id}:{f.description}" not in _incremental_new_keys:
                        continue
                sev = f.severity.value if hasattr(f.severity, "value") else str(f.severity)
                if _level_rank.get(sev, 99) <= _threshold:
                    _failing += 1
        if _failing:
            echo_status(f"Fail-on门禁: ❌ FAIL | {fail_on}及以上 {_failing} 处 (阈值: >0)", fmt)
            # R399: advisory 观察模式 — 裁决照常报告, 退出码不阻断
            sys.exit(0 if advisory else 2)
        echo_status(f"Fail-on门禁: ✅ PASS | {fail_on}及以上 0 处", fmt)
        if not gate:
            _failon_pass = True

    if gate:
        from ai_prompt_toolkit.linter.quality_gate import QualityGate

        qg = QualityGate()
        all_findings_flat = []
        for lint_res in all_results:
            all_findings_flat.extend(lint_res.findings)
        if _incremental_new_keys is not None:
            all_findings_flat = [
                f for f in all_findings_flat if f"{f.rule_id}:{f.description}" in _incremental_new_keys
            ]
        gate_result = qg.evaluate(all_findings_flat, score=avg_score)
        verdict_emoji = {"pass": "✅", "warn": "⚠️", "fail": "❌"}
        echo_status(
            f"Quality Gate: {verdict_emoji.get(gate_result.verdict.value, '')} {gate_result.verdict.value.upper()} | {gate_result.summary}",
            fmt,
        )
        if output:
            report_data["quality_gate"] = gate_result.to_dict()
            # R393: 裁决必须进 artifact —— 该 mutate 此前发生在落盘之后(死代码),
            # CI 读 JSON 永远看不到 gate 裁决。重写一次(仅 write_report 支持的格式;
            # sarif/gitlab 的裁决由退出码 + severity 承载, 属标准语义)。
            if fmt in ("cli", "json", "yaml", "markdown", "csv"):
                write_report(report_data, output, fmt="json" if fmt == "cli" else fmt)
        from ai_prompt_toolkit.linter.quality_gate import verdict_to_exit_code

        # R399: advisory 观察模式 — 裁决照常报告, 退出码不阻断
        sys.exit(0 if advisory else verdict_to_exit_code(gate_result.verdict))

    # R393: 与上方 `if gate:` 解耦 —— gate 面下方已 sys.exit, 这里必须独立 if
    # （此前误写成 elif: 一旦 gate 分支改成不 exit, 所有 artifact 分支会被静默跳过）
    if fmt == "sarif" and output:
        # R348: SARIF uri 需目录前缀(PR 标注映射到文件) — path_map 已在 _view 内
        Path(output).write_text(cast("str", get_adapter("sarif").render(_view)), encoding="utf-8")
        echo_status(f"SARIF报告: {output}", fmt)
    elif fmt in ("gitlab", "gitlab-sast") and output:
        # R390: GitLab artifact — 零 BOM(解析器拒绝 BOM); R399 +gitlab-sast 同通道
        Path(output).write_text(cast("str", get_adapter(fmt).render(_view)), encoding="utf-8")
        # 默认行为零变化(不变式⑤): gitlab 措辞保持 R390 原样(test_r390 断言锚)
        _gl_label = "GitLab Code Quality报告" if fmt == "gitlab" else "GitLab SAST报告"
        echo_status(f"{_gl_label}: {output}", fmt)
    elif fmt == "github" and output:
        # R390: 注解主通道仍是 stdout(上方已 echo); --output 额外留档, 便于审计
        _gh_lines = cast("list[str]", get_adapter("github").render(_view))
        Path(output).write_text("\n".join(_gh_lines) + ("\n" if _gh_lines else ""), encoding="utf-8")
        echo_status(f"GitHub注解: {output}", fmt)
    elif fmt == "html":
        from ai_prompt_toolkit.html_report import generate_html_report

        findings_list = []
        for lint_res in all_results:
            for f in lint_res.findings:
                findings_list.append(
                    {
                        "rule_id": f.rule_id,
                        "severity": str(f.severity.value if hasattr(f.severity, "value") else f.severity),
                        "category": getattr(f, "category", "other"),
                        "name": getattr(f, "name", ""),
                        "message": f.description,
                        "remediation": getattr(f, "remediation", ""),
                    }
                )
        html_path = output or "lint-report.html"
        generate_html_report(findings_list, target, output_path=html_path)
        click.echo(f"HTML报告: {html_path}")

    if watch:
        import time as _time

        from ai_prompt_toolkit.linter.linter import PromptLinter

        click.echo(f"lint --watch: 监听 {target} (Ctrl+C退出)...")
        _watch_linter = PromptLinter()
        _last_mtimes: dict[str, float] = {}
        while True:
            try:
                _current_templates = discover_templates_multi(paths) if paths else discover_templates(target)
                _changed = False
                for _tp in _current_templates:
                    _mt = _tp.stat().st_mtime
                    if _last_mtimes.get(str(_tp)) != _mt:
                        _last_mtimes[str(_tp)] = _mt
                        _changed = True
                if _changed:
                    click.echo(f"\n--- [{_time.strftime('%H:%M:%S')}] 文件变更, 重新lint ---")
                    for _tp in _current_templates:
                        _text = read_prompt_text(_tp)
                        _res = _watch_linter.lint(
                            _tp.name,
                            _text,
                            fix=False,
                            template_type=_detect_template_type(_text),
                            target_model=target_model,
                        )
                        if _res.findings:
                            for _f in _res.findings:
                                _sv = _f.severity.value if hasattr(_f.severity, "value") else str(_f.severity)
                                _mk = {"critical": "🔴", "high": "✗", "medium": "⚠", "low": "ℹ"}.get(_sv, "•")
                                click.echo(f"  {_mk} [{_tp.name}] {_f.rule_id}: {_f.description}")
                        else:
                            click.echo(f"  ✓ [{_tp.name}] 通过")
                _time.sleep(1.0)
            except KeyboardInterrupt:
                click.echo("\nlint --watch: 已停止")
                break
        sys.exit(0)

    if _failon_pass:
        sys.exit(0)
    # R399: advisory 观察模式 — 退出码恒 0（不阻断）, finding/报告面零变化
    sys.exit(
        0
        if advisory
        else determine_exit_code(has_findings=total_findings > 0, error_severity="high" if has_errors else None)
    )


@main.command()
@click.argument("paths", nargs=-1, type=click.Path())
@click.option("--target", "-t", help="扫描目标(文件或目录) — 也可用位置文件参数批传(P1-02/R388)")
@click.option("--provider", help="模板提供者配置文件路径")
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "cli", "sarif", "github", "gitlab", "gitlab-sast"]),
    default="cli",
    help="输出格式(cli/json/sarif/github 注解/gitlab Code Quality/gitlab-sast — 与 lint/agent-lint 对齐)",
)
@click.option("--output", "-o", help="报告输出路径")
@click.option("--incremental", is_flag=True, help="增量扫描模式")
@click.option("--explain", is_flag=True, help="交互式解释: 每个安全发现的详细说明+修复建议")
@click.option(
    "--fix-hint",
    "fix_hint",
    is_flag=True,
    help="CLI 面每个发现下输出'修复:'提示行(与 lint 路径同口径, 默认 off)",
)
@click.option("--resume", is_flag=True, help="恢复模式: 从上次SIGINT中断处继续(参考pytest --lf)")
@click.option(
    "--new-from-rev",
    "new_from_rev",
    default=None,
    metavar="REV",
    help="git原生增量: 只扫描 <REV> 后有变更的模板文件(brownfield免基线) — 与--incremental互斥",
)
@click.option(
    "--advisory",
    is_flag=True,
    help="观察模式(R399): GitHub 注解全降 ::notice + 退出码恒 0 — 首次接入/CI 试跑用, 默认行为零变化",
)
def scan(
    paths: tuple[str, ...],
    target: str | None,
    provider: str | None,
    fmt: str,
    output: str | None,
    incremental: bool,
    explain: bool,
    fix_hint: bool = False,
    resume: bool = False,
    new_from_rev: str | None = None,
    advisory: bool = False,
) -> None:
    """安全扫描：检测Prompt注入、敏感信息泄露等安全风险"""
    from ai_prompt_toolkit.cli_helpers import (
        determine_exit_code,
        discover_templates,
        discover_templates_multi,
        empty_state_tip,
        git_changed_since_rev,
        write_report,
    )
    from ai_prompt_toolkit.security import scan_template
    from ai_prompt_toolkit.security.inheritance_auditor import DictTemplateProvider

    # P1-02 (R388): 位置文件参数与既有文件选择器互斥二选一(与 lint 同契约)
    if paths and (target or new_from_rev):
        click.echo(
            "错误: 位置文件参数与 -t/--target、--new-from-rev 互斥(文件选择器二选一)",
            err=True,
        )
        sys.exit(2)
    if not target and not paths:
        click.echo("错误: 需要 --target/-t 或位置文件参数", err=True)
        sys.exit(2)
    if paths:
        target = paths[0] if len(paths) == 1 else f"{len(paths)} 个位置文件"
    assert target is not None  # P1-02 契约: -t/位置参数二选一必有目标（mypy 收窄锚, 棘轮基线=0 不抬）

    templates = discover_templates_multi(paths) if paths else discover_templates(target)
    if new_from_rev:
        if incremental:
            click.echo("错误: --new-from-rev 与 --incremental 互斥(两套增量语义, 选其一)", err=True)
            sys.exit(2)
        _changed = git_changed_since_rev(new_from_rev, base_dir=target)
        if _changed is None:
            click.echo(
                f"错误: --new-from-rev 失败 — 非 git 仓库或 rev 不存在: {new_from_rev}",
                err=True,
            )
            sys.exit(2)
        _changed_set = {str(p) for p in _changed}
        _total_before = len(templates)
        templates = [t for t in templates if str(t) in _changed_set]
        click.echo(
            f"── git 原生增量 ──\n"
            f"  rev: {new_from_rev} | git 变更模板: {len(_changed)} | "
            f"门禁面 = {len(templates)}/{_total_before} 个(仅 rev 后变更, 未变更/未跟踪文件跳过)"
        )
        if not templates:
            click.echo(f"--new-from-rev {new_from_rev}: 无变更的 prompt 模板 — 门禁面为空, PASS")
            sys.exit(0)
    if not templates:
        click.echo(empty_state_tip("scan"))
        sys.exit(0)

    # R177: 恢复R71的--resume功能
    _scan_done: list[str] = []
    if resume:
        from ai_prompt_toolkit.resume_state import load_progress

        saved = load_progress("scan")
        if saved:
            _scan_done = saved.get("completed_files", [])
            templates = [t for t in templates if str(t) not in set(_scan_done)]
            click.echo(f"恢复进度: 已完成 {len(_scan_done)} 个文件, 剩余 {len(templates)} 个")
        else:
            click.echo("无已保存的进度, 从头开始")
    if resume and not templates:
        from ai_prompt_toolkit.resume_state import clear_progress

        try:
            clear_progress("scan")
        except Exception:
            pass
        click.echo("全部文件已扫描, 无待处理项")
        sys.exit(0)

    prov = DictTemplateProvider({})
    if provider:
        import yaml as _yaml

        from ai_prompt_toolkit.security.inheritance_auditor import DictTemplateProvider

        prov_data = _yaml.safe_load(read_prompt_text(Path(provider)))
        prov = DictTemplateProvider(prov_data or {})

    all_results = []
    total_findings = 0

    for tpl_path in templates:
        text = read_prompt_text(tpl_path)
        result = scan_template(tpl_path.name, text, prov, incremental=incremental)
        all_results.append(result)
        total_findings += len(result.all_findings)
        if resume:
            from ai_prompt_toolkit.resume_state import save_progress

            _scan_done.append(str(tpl_path))
            save_progress("scan", [], _scan_done, [str(t) for t in templates[templates.index(tpl_path) + 1 :]])

        if fmt == "cli" and result.all_findings:
            for f in result.all_findings:
                sev = f.severity.value if hasattr(f.severity, "value") else str(f.severity)
                marker = {"critical": "🔴", "high": "✗", "medium": "⚠", "low": "ℹ"}.get(sev, "•")
                click.echo(f"  {marker} [{result.template_id}] {f.rule_id}: {f.description}")
                if fix_hint:
                    # P5-01: 与 lint 路径同口径的 finding 级"下一步"内联
                    _hint = f.remediation or ""
                    if not _hint:
                        from ai_prompt_toolkit.linter.rules import get_rule as _get_rule

                        _hint_rule = _get_rule(f.rule_id)
                        _hint = _hint_rule.remediation if _hint_rule else ""
                    if _hint:
                        click.echo(f"      修复: {_hint}")
                if explain:
                    click.echo(f"      规则: {f.rule_id} | 严重度: {sev}")
                    click.echo(f"      描述: {f.description}")
                    if hasattr(f, "remediation") and f.remediation:
                        click.echo(f"      修复: {f.remediation}")

    _scan_machine_text: str | None = None
    if fmt == "json":
        # R360-F6: scan json 落 stdout(同 lint F6——此前仅 cli 分支+摘要,
        # 扩展 runScan 的 JSON.parse 永远拿不到数据)。results 与 --output
        # 报告同源; findings=扁平 finding 列表(VSCode 扩展/机器消费契约,
        # Finding.to_dict 单一真源, location 空=文件级)。
        import json as _json

        _flat_findings = [f.to_dict() for r in all_results for f in r.all_findings]
        _scan_json_text = _json.dumps(
            {
                "_report_type": "security_scan",
                "scan_target": target,
                "total_files": len(templates),
                "total_findings": total_findings,
                "findings": _flat_findings,
                "results": report_result_dicts(all_results),
            },
            ensure_ascii=False,
            indent=2,
        )
        # R393: 有 --output 时只落盘（json 与 sarif/gitlab 同口径）
        _scan_machine_text = _scan_json_text
        if not output:
            click.echo(_scan_json_text)
    elif fmt in ("sarif", "github", "gitlab", "gitlab-sast"):
        # R392: scan 机器通道与 lint/agent-lint 同一适配器注册表（零复制 emitter）。
        # 退出码/裁决/finding 面零改动 —— 只多一条输出通道（R399 +gitlab-sast）。
        _scan_view = _scan_results_to_view(all_results, templates, target, advisory=advisory)
        _adapter = get_adapter(fmt)
        if fmt == "github":
            # 注解必须逐行走 stdout, runner 才解释; --output 额外留档
            _gh_lines = cast("list[str]", _adapter.render(_scan_view))
            for _gh_line in _gh_lines:
                click.echo(_gh_line)
            _scan_machine_text = "\n".join(_gh_lines) + ("\n" if _gh_lines else "") if output else None
        else:
            _scan_machine_text = cast("str", _adapter.render(_scan_view))
            if not output:  # 有 --output 时只落盘（大 JSON 不进 stdout 噪音面, lint 同口径）
                click.echo(_scan_machine_text)
    else:
        click.echo(f"\n扫描完成 | 文件: {len(templates)} | 安全发现: {total_findings}")

    if output:
        if fmt in ("json", "sarif", "github", "gitlab", "gitlab-sast"):
            assert _scan_machine_text is not None  # 机器格式必有产物（仅 cli 走 write_report）
            Path(output).write_text(_scan_machine_text, encoding="utf-8")
            echo_status(f"报告: {output}", fmt)
        else:
            report_data = {
                "_report_type": "security_scan",
                "scan_target": target,
                "total_files": len(templates),
                "total_findings": total_findings,
                "results": report_result_dicts(all_results),
            }
            write_report(report_data, output, fmt=fmt)
            echo_status(f"报告: {output}", fmt)

    has_critical = any(any(f.severity.value in ("critical", "high") for f in r.all_findings) for r in all_results)
    # R399: advisory 观察模式 — 退出码恒 0（不阻断）, finding/报告面零变化
    sys.exit(
        0
        if advisory
        else determine_exit_code(has_findings=total_findings > 0, error_severity="high" if has_critical else None)
    )


@main.command(name="token")
@click.option("--target", "-t", required=True, help="分析目标(文件或目录)")
@click.option("--model", "-m", default="default", help="目标模型(如gpt-4o/deepseek/qwen/pangu)")
@click.option("--compare", is_flag=True, help="多模型成本对比")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
@click.option("--output", "-o", help="报告输出路径")
def token_cmd(target: str, model: str, compare: bool, fmt: str, output: str | None) -> None:
    """Token分析：估算Token消耗、成本和优化建议"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import discover_templates
    from ai_prompt_toolkit.linter.token_analyzer import analyze_prompt_tokens, compare_models

    templates = discover_templates(target)
    if not templates:
        click.echo("未找到模板文件")
        sys.exit(0)

    # R394: 此前 `--format` 是**死选项**（函数体从不读 fmt）—— 传 `--format json`
    # 仍然只打人类可读文本; `--compare --output` 也完全忽略 -o。
    # 现在: json 面产出结构化报告（单/多文件同形: files 列表）, cli 面逐字节不变;
    # --compare 也支持 -o; 状态/落盘提示走 R393 的 echo_status 契约。
    payload_files: list[dict[str, Any]] = []
    for tpl_path in templates:
        text = read_prompt_text(tpl_path)

        if compare:
            comp = compare_models(text)
            payload_files.append({"path": tpl_path.name, "compare": comp.to_dict()})
            if fmt == "cli":
                click.echo(f"\n📊 [{tpl_path.name}] 多模型Token对比 (文本长度: {len(text)} chars)")
                click.echo(f"  {'模型':<16} {'Token数':>8} {'输入成本($)':>12} {'输出成本($)':>12}")
                click.echo(f"  {'─' * 16} {'─' * 8} {'─' * 12} {'─' * 12}")
                for est in comp.estimates:
                    click.echo(
                        f"  {est.model:<16} {est.estimated_tokens:>8} {est.estimated_input_cost_usd:>12.6f} {est.estimated_output_cost_usd:>12.6f}"
                    )
                click.echo(f"\n  💰 最便宜: {comp.cheapest_model} | 🎯 最少Token: {comp.most_efficient_model}")
        else:
            result = analyze_prompt_tokens(text, model)
            payload_files.append({"path": tpl_path.name, "analysis": result.to_dict()})
            if fmt == "cli":
                est = result.estimate
                click.echo(f"\n📊 [{tpl_path.name}] Token分析")
                click.echo(f"  模型: {est.model} | 字符数: {est.char_count} | Token数: {est.estimated_tokens}")
                click.echo(
                    f"  输入成本: ${est.estimated_input_cost_usd:.6f}/1K | 输出成本: ${est.estimated_output_cost_usd:.6f}/1K"
                )
                if result.savings_tokens > 0:
                    click.echo(f"  💡 可优化: {result.savings_tokens} tokens ({result.savings_percent:.1f}%)")
                for s in result.suggestions[:3]:
                    click.echo(f"    - [{s.priority}] {s.description}")

    payload = _json.dumps(
        {
            "_report_type": "token_analysis",
            "model": model,
            "compare": compare,
            "total_files": len(payload_files),
            "files": payload_files,
        },
        ensure_ascii=False,
        indent=2,
    )
    if fmt == "json":
        if output:
            Path(output).write_text(payload, encoding="utf-8")
            echo_status(f"报告: {output}", fmt)
        else:
            click.echo(payload)
    elif output:
        # 历史行为保留: cli 面 -o 落 JSON（此前仅非 compare 分支写, 且多文件只剩最后一个）
        Path(output).write_text(payload, encoding="utf-8")
        click.echo(f"报告: {output}")


def _write_trace_json(tracer: object, path: Path) -> None:
    """U1: 将tracer的span树落盘为JSON(OTLP兼容), 供Langfuse/Jaeger/Grafana消费"""
    trace_data = tracer.to_dict()  # type: ignore[attr-defined]
    to_otlp = getattr(tracer, "to_otlp_json", None)
    if callable(to_otlp):
        trace_data["otlp"] = json.loads(to_otlp())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(trace_data, ensure_ascii=False, indent=2), encoding="utf-8")
