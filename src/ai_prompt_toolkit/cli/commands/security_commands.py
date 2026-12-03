"""CLI命令 — 安全相关命令。

从cli_core.main group导入并注册命令。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, cast

import click

from ai_prompt_toolkit.cli_core import main
from ai_prompt_toolkit.cli_helpers import echo_status, hash_file_map, read_prompt_text


@main.command(name="canary")
@click.option("--prompt", "-p", help="注入Canary Token的Prompt文件路径")
@click.option("--check", "-c", help="检测泄露的LLM输出文件路径")
@click.option("--count", type=int, default=3, help="生成Canary Token数量(默认3)")
@click.option("--output", "-o", help="输出路径")
def canary_cmd(prompt: str | None, check: str | None, count: int, output: str | None) -> None:
    """Canary Token泄露防护：注入追踪标记/检测系统Prompt泄露"""
    import re

    from ai_prompt_toolkit.security.unicode_guard import (
        check_unicode_threats,
        clean_unicode,
        inject_canary_tokens,
    )

    if check:
        check_path = Path(check)
        if check_path.exists():
            output_text = read_prompt_text(check_path)
        else:
            output_text = check

        uni_findings = check_unicode_threats(output_text)
        if uni_findings:
            click.echo("Unicode威胁检测:")
            for f in uni_findings:
                marker = "✗" if f.severity.value in ("critical", "high") else "⚠"
                click.echo(f"  {marker} [{f.rule_id}] {f.description}")

        cleaned, clean_result = clean_unicode(output_text)
        if clean_result.was_modified:
            click.echo(f"\nUnicode清洗: {clean_result.original_length}→{clean_result.cleaned_length}字符")
            click.echo(f"  不可见字符: {sum(clean_result.invisible_chars_found.values())}个")
            click.echo(f"  RTL覆盖: {sum(clean_result.rtl_overrides_found.values())}个")
            click.echo(f"  同形字: {len(clean_result.homoglyphs_found)}个")
            click.echo(f"  风险等级: {clean_result.risk_level}")

        canary_matches = re.findall(r"::CANARY_[A-Z0-9]+::", output_text)
        if canary_matches:
            click.echo(f"\n⚠ 检测到{len(canary_matches)}个Canary Token泄露!")
            click.echo(f"  泄露标记: {', '.join(canary_matches)}")
            click.echo("  → 系统Prompt可能已被LLM输出泄露")
        else:
            click.echo("\n✓ 未检测到Canary Token泄露")

        if output and clean_result.was_modified:
            out_path = Path(output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(cleaned, encoding="utf-8")
            click.echo(f"清洗后内容: {output}")

    elif prompt:
        prompt_path = Path(prompt)
        if prompt_path.exists():
            prompt_text = read_prompt_text(prompt_path)
        else:
            prompt_text = prompt

        injected, tokens = inject_canary_tokens(prompt_text, count)
        click.echo(f"已注入{len(tokens)}个Canary Token:")
        for t in tokens:
            click.echo(f"  {t.token_string}")

        if output:
            out_path = Path(output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(injected, encoding="utf-8")
            click.echo(f"注入后文件: {output}")
        else:
            click.echo("\n--- 注入后内容 ---")
            click.echo(injected[:500] + ("..." if len(injected) > 500 else ""))

        click.echo("\n检测方法: 将LLM输出通过 'prompt-cli canary -c <output_file>' 检查泄露")
    else:
        click.echo("错误: 请指定 --prompt(注入) 或 --check(检测)", err=True)
        sys.exit(2)


@main.command(name="score")
@click.option("--target", "-t", required=True, help="目标Prompt文件")
@click.option("--format", "fmt", type=click.Choice(["cli", "json"]), default="cli", help="输出格式")
def score_cmd(target: str, fmt: str) -> None:
    """一键安全评分(0-100分)"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.output import console

    target_path = resolve_path(target)
    if not target_path.exists():
        click.echo(f"文件不存在: {target}", err=True)
        sys.exit(3)

    text = read_prompt_text(target_path)

    from ai_prompt_toolkit.linter.linter import PromptLinter
    from ai_prompt_toolkit.security.injection_detector import InjectionDetector
    from ai_prompt_toolkit.security.pii_detector import PIIDetector
    from ai_prompt_toolkit.security.prompt_scorecard import Decision, compute_scorecard
    from ai_prompt_toolkit.security.structural_analyzer import check_structural
    from ai_prompt_toolkit.security.zh_injection_rules import ZH_INJECTION_RULES

    linter = PromptLinter()
    lint_result = linter.lint(target_path.name, text)
    lint_findings = lint_result.findings if hasattr(lint_result, "findings") else []

    detector = InjectionDetector(extra_rules=ZH_INJECTION_RULES)
    sec_findings = detector.detect(text)

    pii = PIIDetector()
    pii_finding = pii.check(text)
    if pii_finding:
        sec_findings.append(pii_finding)

    struct_finding = check_structural(text)
    if struct_finding:
        sec_findings.append(struct_finding)

    all_findings = list(lint_findings) + sec_findings
    scorecard = compute_scorecard(all_findings, lint_score=lint_result.score if hasattr(lint_result, "score") else None)

    # R212-5: 四维健康分(Security/Quality/Completeness/Cost, A–F) — 全部派生自
    # 现有组件(scorecard扣分制/lint_score/结构规则命中/token_analyzer×pricing)
    from ai_prompt_toolkit.security.health_score import compute_health_score

    health = compute_health_score(all_findings, lint_result.score if hasattr(lint_result, "score") else None, text)

    if fmt == "json":
        payload = scorecard.to_dict()
        payload["health"] = health  # 只增不改: 旧JSON消费者不受影响
        click.echo(_json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        grade_colors = {"A": "green", "B": "cyan", "C": "yellow", "D": "red", "F": "bold red"}
        gc = grade_colors.get(scorecard.grade.value, "white")
        console.print(
            f"\n[bold]安全评分卡: [{gc}]{scorecard.overall_score}/100 ({scorecard.grade.value})[/{gc}][/bold]"
        )
        console.print(f"  决策: [bold]{scorecard.decision.value.upper()}[/bold] | {scorecard.summary}")
        console.print(
            f"  发现: {scorecard.total_findings} (严重:{scorecard.critical_count} 高危:{scorecard.high_count} 中危:{scorecard.medium_count} 低危:{scorecard.low_count})"
        )
        console.print("\n  [bold]维度评分:[/bold]")
        for dim in scorecard.dimensions:
            bar_len = 20
            filled = int(dim.ratio * bar_len)
            bar = "█" * filled + "░" * (bar_len - filled)
            console.print(f"  {dim.name:10s} [{bar}] {dim.earned}/{dim.max_points}")
        console.print("\n  [bold]四维健康分 (R212-5, 短板决定总评级):[/bold]")
        hc = grade_colors.get(health["overall_grade"], "white")
        console.print(f"  总评级: [{hc}][bold]{health['overall_grade']}[/bold][/{hc}]")
        _dim_zh = {"security": "安全", "quality": "质量", "completeness": "完整性", "cost": "成本"}
        for key in ("security", "quality", "completeness", "cost"):
            d = health[key]
            dgc = grade_colors.get(d["grade"], "white")
            extra = ""
            if key == "cost":
                extra = f" ({d['tokens']} tokens, ${d['cost_per_1k_calls_usd']:.4f}/1k次, {d['model']})"
            if key == "completeness" and d.get("violated"):
                extra = f" (违反: {', '.join(d['violated'])})"
            console.print(f"  {_dim_zh[key]:4s} {d['score']:>3d}/100 [{dgc}]{d['grade']}[/{dgc}]{extra}")

    if scorecard.decision == Decision.BLOCK:
        sys.exit(2)
    elif scorecard.decision == Decision.WARN:
        sys.exit(1)


@main.command(name="engine")
@click.option("--target", "-t", required=True, help="目标Prompt文件")
@click.option("--format", "fmt", type=click.Choice(["cli", "json"]), default="cli", help="输出格式")
@click.option("--session", "-s", default="", help="会话ID(启用炎症级联)")
@click.option("--no-inflammation", is_flag=True, help="禁用炎症级联")
def engine_cmd(target: str, fmt: str, session: str, no_inflammation: bool) -> None:
    """多层融合注入检测引擎(5层+元分类器融合)"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.output import console
    from ai_prompt_toolkit.security.engine import FusionEngine
    from ai_prompt_toolkit.security.prompt_scorecard import Decision

    target_path = resolve_path(target)
    if not target_path.exists():
        click.echo(f"文件不存在: {target}", err=True)
        sys.exit(3)

    text = read_prompt_text(target_path)
    engine = FusionEngine(enable_inflammation=not no_inflammation)
    result = engine.analyze(text, session_id=session)

    if fmt == "json":
        click.echo(_json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        decision_colors = {"allow": "green", "warn": "yellow", "block": "bold red"}
        dc = decision_colors.get(result.decision.value, "white")
        console.print("\n[bold]融合引擎分析结果:[/bold]")
        console.print(
            f"  风险分数: {result.risk_score:.4f} | 校准分数: {result.calibrated_score:.4f} | 置信度: {result.confidence:.4f}"
        )
        console.print(f"  决策: [{dc}]{result.decision.value.upper()}[/{dc}]")
        console.print(f"  耗时: {result.scan_time_ms:.2f}ms")

        console.print("\n  [bold]各层结果:[/bold]")
        for lr in result.layer_results:
            status = "[green]✓[/green]" if lr.score < 0.1 else "[red]✗[/red]"
            console.print(f"  {status} {lr.layer:20s} score={lr.score:.4f}  latency={lr.latency_ms:.2f}ms")
            if lr.evidence:
                for ev in lr.evidence[:2]:
                    console.print(f"      {ev[:70]}")

        if result.findings:
            console.print(f"\n  [bold yellow]发现 {len(result.findings)} 个问题:[/bold yellow]")
            for f in result.findings[:10]:
                console.print(f"  [{f.rule_id}] {f.description[:80]}")

    if result.decision == Decision.BLOCK:
        sys.exit(2)
    elif result.decision == Decision.WARN:
        sys.exit(1)


@main.command(name="badge")
@click.option("--target", "-t", required=True, help="目标Prompt文件")
@click.option("--output", "-o", required=True, help="输出SVG文件路径")
@click.option("--compact", is_flag=True, help="紧凑模式(仅评分+等级)")
@click.option(
    "--theme", type=click.Choice(["light", "dark", "huawei"]), default="light", help="主题(light/dark/huawei)"
)
def badge_cmd(target: str, output: str, compact: bool, theme: str) -> None:
    """生成安全评分徽章SVG"""
    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.linter.linter import PromptLinter
    from ai_prompt_toolkit.output import success
    from ai_prompt_toolkit.security.badge import Theme, generate_scorecard_badge_file
    from ai_prompt_toolkit.security.injection_detector import InjectionDetector
    from ai_prompt_toolkit.security.pii_detector import PIIDetector
    from ai_prompt_toolkit.security.prompt_scorecard import compute_scorecard
    from ai_prompt_toolkit.security.structural_analyzer import check_structural
    from ai_prompt_toolkit.security.zh_injection_rules import ZH_INJECTION_RULES

    target_path = resolve_path(target)
    if not target_path.exists():
        click.echo(f"文件不存在: {target}", err=True)
        sys.exit(3)

    text = read_prompt_text(target_path)

    linter = PromptLinter()
    lint_result = linter.lint(target_path.name, text)
    lint_findings = lint_result.findings if hasattr(lint_result, "findings") else []

    detector = InjectionDetector(extra_rules=ZH_INJECTION_RULES)
    sec_findings = detector.detect(text)

    pii = PIIDetector()
    pii_finding = pii.check(text)
    if pii_finding:
        sec_findings.append(pii_finding)

    struct_finding = check_structural(text)
    if struct_finding:
        sec_findings.append(struct_finding)

    all_findings = list(lint_findings) + sec_findings
    scorecard = compute_scorecard(all_findings, lint_score=lint_result.score if hasattr(lint_result, "score") else None)

    # R199: click.Choice返回str, 收窄为Theme字面量
    generate_scorecard_badge_file(scorecard, output, compact=compact, theme=cast("Theme", theme))
    success(f"评分徽章已生成到 {output} (评分: {scorecard.overall_score}/100 {scorecard.grade.value})")


@main.command(name="mcp-lint")
@click.option("--target", "-t", required=True, help="MCP配置文件或目录(目录自动发现含mcpServers/servers的.json)")
@click.option("--format", "fmt", type=click.Choice(["cli", "json", "gitlab-sast"]), default="cli", help="输出格式")
@click.option("--output", "-o", help="报告输出路径(JSON / gitlab-sast)")
@click.option(
    "--fail-on",
    "fail_on",
    type=click.Choice(["critical", "high"]),
    default=None,
    help="CI门禁: 该级别及以上finding>0时退出码2",
)
@click.option(
    "--advisory",
    is_flag=True,
    help="观察模式(R399): 退出码恒 0 — 首次接入/CI 试跑用, 默认行为零变化",
)
@click.option(
    "--baseline",
    "baseline_path",
    type=click.Path(exists=True, dir_okay=False),
    default=None,
    help="已批准description基线JSON({server: sha256}) — 传入后启用rug pull检测(MCP-109漂移/MCP-110未批准)",
)
@click.option(
    "--baseline-out",
    "baseline_out",
    type=click.Path(dir_okay=False),
    default=None,
    help="生成/批准description基线到该路径(纯生成模式, 本次不做基线比对; 批准后独立commit留痕)",
)
def mcp_lint_cmd(
    target: str,
    fmt: str,
    output: str | None,
    fail_on: str | None,
    baseline_path: str | None,
    baseline_out: str | None,
    advisory: bool = False,
) -> None:
    """MCP配置安全扫描：配置级8项检查 + tool描述security族Lint规则 + rug pull检测(R227) + Risk Score"""
    import json as _json

    from ai_prompt_toolkit.security.mcp_config_scanner import (
        compute_risk_score,
        discover_mcp_configs,
        fingerprint_servers,
        scan_mcp_config,
    )

    files = discover_mcp_configs(target)
    if not files:
        click.echo(f"错误: 未发现MCP配置文件 — {target}", err=True)
        sys.exit(3)

    if baseline_out:
        # 生成/批准模式: 提取description指纹并合并既有基线(既有保留, 本次覆盖)
        merged: dict[str, str] = {}
        if Path(baseline_out).exists():
            try:
                existing = _json.loads(Path(baseline_out).read_text(encoding="utf-8"))
                if isinstance(existing, dict):
                    merged = {k: v for k, v in existing.items() if isinstance(k, str) and isinstance(v, str)}
            except (OSError, _json.JSONDecodeError):
                pass
        for f in files:
            try:
                merged.update(fingerprint_servers(f.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError, _json.JSONDecodeError):
                continue
        Path(baseline_out).write_text(_json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        click.echo(f"已批准description基线: {baseline_out} ({len(merged)} servers) — 请独立commit留痕")
        sys.exit(0)

    description_baseline: dict[str, str] | None = None
    if baseline_path:
        try:
            baseline_data = _json.loads(Path(baseline_path).read_text(encoding="utf-8"))
        except (_json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
            click.echo(f"错误: 基线文件不可读 — {baseline_path} ({e})", err=True)
            sys.exit(3)
        if not isinstance(baseline_data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in baseline_data.items()
        ):
            click.echo("错误: 基线格式应为 {server名: sha256字符串} 的JSON对象", err=True)
            sys.exit(3)
        description_baseline = baseline_data

    file_reports: list[dict[str, Any]] = []
    parse_errors = 0
    for f in files:
        try:
            findings = scan_mcp_config(
                f.read_text(encoding="utf-8"), source=f.name, description_baseline=description_baseline
            )
        except _json.JSONDecodeError as e:
            parse_errors += 1
            click.echo(f"⚠ {f.name}: JSON解析失败({e.msg}), 已跳过", err=True)
            continue
        score, band = compute_risk_score(findings)
        file_reports.append(
            {
                "path": str(f),
                "risk_score": score,
                "risk_band": band,
                "finding_count": len(findings),
                "findings": [x.to_dict() for x in findings],
            }
        )

    all_findings = [x for r in file_reports for x in r["findings"]]
    total = len(all_findings)

    _mcp_payload = _json.dumps(
        {
            "total_files": len(file_reports),
            "parse_errors": parse_errors,
            "total_findings": total,
            "files": file_reports,
        },
        ensure_ascii=False,
        indent=2,
    )
    _mcp_sast_text: str | None = None
    if fmt == "json":
        # R393: 有 --output 时只落盘（stdout = 产物本体唯一载体）
        if not output:
            click.echo(_mcp_payload)
    elif fmt == "gitlab-sast":
        # R399: SAST 报告 — 与 lint/scan/agent-lint 同一适配器注册表（零复制 emitter）
        from ai_prompt_toolkit.output_adapters import get_adapter

        _mcp_sast_text = cast("str", get_adapter("gitlab-sast").render(_mcp_reports_to_view(file_reports)))
        if not output:
            click.echo(_mcp_sast_text)
    else:
        for r in file_reports:
            icon = {"LOW": "🟢", "MEDIUM": "🟡", "HIGH": "🟠", "CRITICAL": "🔴"}.get(r["risk_band"], "⚪")
            click.echo(f"{icon} {r['path']} | Risk {r['risk_score']}/100 ({r['risk_band']}) | {r['finding_count']} 处")
            for x in r["findings"]:
                marker = "✗" if x["severity"] in ("critical", "high") else "⚠"
                click.echo(f"  {marker} [{x['rule_id']}] {x['description']}")
        click.echo(f"\n共 {len(file_reports)} 个配置文件, {total} 处发现, {parse_errors} 个解析失败")

    if output:
        if fmt == "gitlab-sast":
            assert _mcp_sast_text is not None  # 机器格式必有产物（仅 cli 不落盘, scan 同口径）
            Path(output).write_text(_mcp_sast_text, encoding="utf-8")
        else:
            Path(output).write_text(_mcp_payload, encoding="utf-8")
        # R393: 落盘提示按 stdio 契约分流（json 格式→stderr, stdout 只放产物）
        echo_status(f"报告: {output}", fmt)

    if fail_on:
        rank = {"critical": 0, "high": 1}
        # 低于门禁阈值的级别(medium/low/info)不构成breach — 用99兜底防KeyError
        breach = [x for x in all_findings if rank.get(x["severity"], 99) <= rank[fail_on]]
        if breach:
            echo_status(f"MCP门禁: ❌ FAIL | {fail_on}及以上 {len(breach)} 处", fmt)
            # R399: advisory 观察模式 — 裁决照常报告, 退出码不阻断
            sys.exit(0 if advisory else 2)
        echo_status(f"MCP门禁: ✅ PASS | {fail_on}及以上 0 处", fmt)
        sys.exit(3 if parse_errors else 0)

    from ai_prompt_toolkit.cli_helpers import determine_exit_code

    sevs = {x["severity"] for x in all_findings}
    error_severity = (
        "critical"
        if "critical" in sevs
        else "high"
        if "high" in sevs
        else "medium"
        if "medium" in sevs
        else ("low" if sevs else None)
    )
    _mcp_code = determine_exit_code(has_errors=parse_errors > 0, has_findings=total > 0, error_severity=error_severity)
    # R399: advisory 只拦裁决码(0/1/2); 解析错误(3)是命令级错误, 观察模式也不掩盖
    sys.exit(_mcp_code if _mcp_code >= 3 else (0 if advisory else _mcp_code))


def _rel_posix(path: str) -> str:
    """CI 报告路径: 仓库相对 posix(Code Scanning 要求); 仓库外回落绝对 posix。"""
    try:
        return Path(path).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _mcp_reports_to_view(reports: list[dict[str, Any]]) -> Any:
    """R399: mcp-lint 报告 → 中性 ``LintOutputView``（gitlab-sast 通道）。

    mcp finding 是 dict（无 category 字段）→ ``SimpleNamespace(**x)`` 桥接后,
    adapter 的 ``getattr(f, "category", "")`` 回落 "Security"（SAST 默认类别）。
    """
    from types import SimpleNamespace

    from ai_prompt_toolkit.output_adapters import LintOutputView

    results = []
    total = 0
    for r in reports:
        findings = [SimpleNamespace(**x) for x in r["findings"]]
        total += len(findings)
        results.append(SimpleNamespace(template_id=_rel_posix(str(r["path"])), findings=findings))
    return LintOutputView(
        results=results,
        target="",
        total_files=len(reports),
        total_findings=total,
    )


def _agent_reports_to_view(reports: list[dict[str, Any]], advisory: bool = False) -> Any:
    """R391 F1: agent-lint 报告 → 中性 ``LintOutputView``（6 路适配器共用单一视图）。

    与 ``lint`` 的差别只有一处: agent finding 的 ``location`` 是切片锚
    （``::skill:<file>::frontmatter:<key>``）而非行号 → ``parse_location`` 返回
    None → GitHub 注解省略 line/col、GitLab 不写 ``lines.begin``、SARIF 为文件级
    result。CSV/注解失去行号的补偿: 描述文本已内嵌 ``[anchor]`` 前缀（R389 契约）,
    不伪造行号。
    """
    from types import SimpleNamespace

    from ai_prompt_toolkit.output_adapters import LintOutputView
    from ai_prompt_toolkit.types import Finding

    results = []
    total = 0
    for r in reports:
        findings = [Finding.from_dict(x) for x in r["findings"]]
        total += len(findings)
        # template_id 直接用仓库相对 posix 路径 → path_map 无需再映射(_finding_path 回落)
        results.append(SimpleNamespace(template_id=_rel_posix(str(r["path"])), findings=findings))
    return LintOutputView(
        results=results,
        target="",
        total_files=len(reports),
        total_findings=total,
        advisory=advisory,
        # R400-IMP-10: 输入哈希表(键=rel posix 路径=结果 template_id)
        input_hashes=hash_file_map((_rel_posix(str(r["path"])), Path(r["path"])) for r in reports),
    )


@main.command(name="agent-lint")
@click.option(
    "--target",
    "-t",
    help="agentic 配置文件或目录(SKILL.md/AGENTS.md/CLAUDE.md/GEMINI.md/.claude/agents/*.md/MCP manifest .json)",
)
@click.argument("paths", nargs=-1, type=click.Path(exists=True))
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["cli", "json", "sarif", "github", "gitlab", "gitlab-sast"]),
    default="cli",
    help="输出格式(cli/json/sarif/github 注解/gitlab Code Quality/gitlab-sast — 与 lint 对齐)",
)
@click.option("--output", "-o", help="报告输出路径(JSON/SARIF/GitLab Code Quality/GitHub 注解留档)")
@click.option(
    "--fail-on",
    "fail_on",
    type=click.Choice(["critical", "high"]),
    default=None,
    help="CI门禁: 该级别及以上finding>0时退出码2",
)
@click.option(
    "--advisory",
    is_flag=True,
    help="观察模式(R399): GitHub 注解全降 ::notice + 退出码恒 0 — 首次接入/CI 试跑用, 默认行为零变化",
)
@click.option(
    "--full",
    is_flag=True,
    help="SKILL.md/指令文件启用全规则面(默认 security 族 — R213/R269 收窄纪律, IPI 命令的默认裁决面与其命名一致)",
)
def agent_lint_cmd(
    target: str | None,
    paths: tuple[str, ...],
    fmt: str,
    output: str | None,
    fail_on: str | None,
    full: bool,
    advisory: bool = False,
) -> None:
    """Agentic 面内容级扫描(P4-11)：SKILL.md/指令文件 × security 族规则 + MCP manifest(tools[]/mcpServers) 委托 mcp-lint 引擎。

    与 mcp-lint 关系(18 号设计 DoD ①)：mcp-lint = MCP 配置深面(配置级 MCP-101~112
    + rug pull 基线)；agent-lint = agentic 文件统一面(.json 清单同引擎同裁决 +
    SKILL.md/指令文件切片扫描)。CI 协同: 两命令都可扫 .json 清单(互为校验),
    SKILL.md/指令文件只走本命令。
    """
    import json as _json

    from ai_prompt_toolkit.cli_helpers import determine_exit_code
    from ai_prompt_toolkit.security.agent_config_scanner import discover_agent_files, scan_agent_targets

    # P1-02 (R388) 同款契约: 位置文件参数与 -t 互斥二选一(防歧义显式契约)
    if paths and target:
        click.echo("错误: 位置文件参数与 -t/--target 互斥(文件选择器二选一)", err=True)
        sys.exit(2)
    if not target and not paths:
        click.echo("错误: 需要 -t/--target 或位置文件参数(SKILL.md/AGENTS.md/CLAUDE.md/MCP manifest)", err=True)
        sys.exit(2)

    if paths:
        discovered: list[tuple[Path, str]] = []
        for raw in paths:
            discovered.extend(discover_agent_files(raw))
        files = sorted(dict(discovered).items())  # dict 去重(同路径后者覆盖)
        label = paths[0] if len(paths) == 1 else f"{len(paths)} 个位置文件"
    else:
        assert target is not None  # 上方校验后 -t/位置参数二选一必有目标（mypy 收窄锚, 棘轮基线=0 不抬）
        label = target
        files = discover_agent_files(target)

    if not files:
        click.echo(
            f"错误: 未发现 agentic 配置文件 — {label}"
            "（识别面: SKILL.md / AGENTS.md / CLAUDE.md / GEMINI.md / .claude/agents/*.md / MCP manifest 形态 .json）",
            err=True,
        )
        sys.exit(3)

    reports = scan_agent_targets(files, full=full)
    all_findings = [x for r in reports for x in r["findings"]]
    total = len(all_findings)

    _payload_json = _json.dumps(
        {
            "target": label,
            "total_files": len(reports),
            "total_findings": total,
            "files": reports,
        },
        ensure_ascii=False,
        indent=2,
    )
    # R391 F1: 机器格式统一走 output_adapters 六路（与 lint 同一真源, 零复制 emitter）
    from ai_prompt_toolkit.output_adapters import get_adapter

    _view = _agent_reports_to_view(reports, advisory=advisory)
    _machine_text: str | None = None
    if fmt == "json":
        _machine_text = _payload_json
        # R393: 有 --output 时只落盘（stdout = 产物本体唯一载体, 同 lint/scan 口径）
        if not output:
            click.echo(_machine_text)
    elif fmt == "sarif":
        _machine_text = cast("str", get_adapter("sarif").render(_view))
        if not output:
            click.echo(_machine_text)
    elif fmt == "gitlab":
        # 与 lint 同口径: 有 --output 时只落盘（大 JSON 不进 stdout 噪音面）
        _machine_text = cast("str", get_adapter("gitlab").render(_view))
        if not output:
            click.echo(_machine_text)
    elif fmt == "gitlab-sast":
        # R399: SAST 报告 — 与 gitlab 同口径（无 output 时 stdout 即报告体）
        _machine_text = cast("str", get_adapter("gitlab-sast").render(_view))
        if not output:
            click.echo(_machine_text)
    elif fmt == "github":
        # 注解必须逐行走 stdout 才被 runner 解释; --output 额外留档（审计副本）
        _gh_lines = cast("list[str]", get_adapter("github").render(_view))
        for _line in _gh_lines:
            click.echo(_line)
        if output:
            _machine_text = "\n".join(_gh_lines) + ("\n" if _gh_lines else "")
    else:
        for r in reports:
            icon = {"LOW": "🟢", "MEDIUM": "🟡", "HIGH": "🟠", "CRITICAL": "🔴"}.get(r["risk_band"], "⚪")
            click.echo(
                f"{icon} {r['path']} ({r['target_type']}) | Risk {r['risk_score']}/100 ({r['risk_band']}) | {r['finding_count']} 处"
            )
            for x in r["findings"]:
                marker = "✗" if x["severity"] in ("critical", "high") else "⚠"
                click.echo(f"  {marker} [{x['rule_id']}] {x['description']}")
                if x.get("remediation"):
                    click.echo(f"    ↳ {x['remediation']}")
        click.echo(f"\n共 {len(reports)} 个 agentic 文件, {total} 处发现 (规则面: {'全量' if full else 'security 族'})")

    if output:
        assert _machine_text is not None  # 仅机器格式会带产物（cli 格式无落盘语义）
        Path(output).write_text(_machine_text, encoding="utf-8")
        echo_status(f"报告: {output}", fmt)

    if fail_on:
        rank = {"critical": 0, "high": 1}
        # 低于门禁阈值的级别(medium/low/info)不构成breach — 用99兜底防KeyError
        breach = [x for x in all_findings if rank.get(x["severity"], 99) <= rank[fail_on]]
        if breach:
            echo_status(f"Agent门禁: ❌ FAIL | {fail_on}及以上 {len(breach)} 处", fmt)
            # R399: advisory 观察模式 — 裁决照常报告, 退出码不阻断
            sys.exit(0 if advisory else 2)
        echo_status(f"Agent门禁: ✅ PASS | {fail_on}及以上 0 处", fmt)
        sys.exit(0)

    sevs = {x["severity"] for x in all_findings}
    error_severity = (
        "critical"
        if "critical" in sevs
        else "high"
        if "high" in sevs
        else "medium"
        if "medium" in sevs
        else ("low" if sevs else None)
    )
    # R399: advisory 观察模式 — 退出码恒 0（不阻断）, finding/报告面零变化
    sys.exit(
        0 if advisory else determine_exit_code(has_errors=False, has_findings=total > 0, error_severity=error_severity)
    )
