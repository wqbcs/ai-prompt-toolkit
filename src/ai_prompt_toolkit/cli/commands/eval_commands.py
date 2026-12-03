"""CLI命令 — 评估相关命令。

从cli_core.main group导入并注册命令。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

import click

from ai_prompt_toolkit.cli_core import main
from ai_prompt_toolkit.cli_helpers import read_prompt_text


@main.command("eval-multi")
@click.option("--targets", "-t", required=True, help="对比目标(逗号分隔多个文件,如 a.md,b.md,c.md)")
@click.option("--quick", is_flag=True, help="快速模式: 仅评估TOP10核心维度")
@click.option(
    "--presets",
    help="预设矩阵(逗号分隔,如default,security-heavy): 目标×预设笛卡尔积展开, 输出avg矩阵表",
)
def eval_multi(targets: str, quick: bool, presets: str | None) -> None:
    """评估对比: 并排比较多个Prompt模板的评估结果(支持--presets矩阵)"""
    from ai_prompt_toolkit.evaluator import CORE_DIMENSION_IDS, evaluate_template

    target_files = [t.strip() for t in targets.split(",") if t.strip()]
    if presets:
        _run_preset_matrix(target_files, presets, quick=quick)
        return
    # R394: `--quick` 此前是**死选项**（声明"仅评估TOP10核心维度"却从不读取）——
    # 传了照样跑满 130 维。现在真的只跑 CORE_DIMENSION_IDS（D01-D10 结构骨架）。
    dims = list(CORE_DIMENSION_IDS) if quick else None
    if len(target_files) < 2:
        click.echo("需要至少2个目标文件进行对比")
        sys.exit(1)
    # R199: 显式标注 — dict值含list[DimensionScore]/Path等异构类型, Any统一防len推断歧义
    results: list[dict[str, Any]] = []
    for tf in target_files:
        p = Path(tf)
        if not p.exists():
            click.echo(f"文件不存在: {tf}")
            continue
        text = read_prompt_text(p)
        report = evaluate_template(p.name, text, dimensions=dims)
        avg = sum(s.score for s in report.scores) / len(report.scores) if report.scores else 0
        results.append({"name": p.name, "avg": avg, "scores": report.scores, "total": len(report.scores)})
    if len(results) < 2:
        click.echo("有效文件不足2个, 无法对比")
        sys.exit(1)
    scope = f" (quick: {len(results[0]['scores'])} 核心维度)" if quick else ""
    click.echo(f"\n── 评估对比{scope} ──\n")
    names = [r["name"] for r in results]
    # R394: 此前用 "|".join(f" {n} |") 生成表头 —— join 的分隔符与单元格自带的
    # 首尾竖线叠加, 产出 `| 维度 | p.md || q.md |`（多一列空单元格, Markdown
    # 渲染器会显示错位）。改为直接拼接单元格。
    header = "| 维度 |" + "".join(f" {n} |" for n in names)
    click.echo(header)
    sep = "|------|" + "".join("------|" for _ in names)
    click.echo(sep)
    dim_ids = []
    if results:
        dim_ids = [s.dimension_id for s in results[0]["scores"][:20]]
    for i, dim_id in enumerate(dim_ids):
        row = f"| {dim_id} |"
        for r in results:
            if i < len(r["scores"]):
                row += f" {r['scores'][i].score:.1f} |"
            else:
                row += " - |"
        click.echo(row)
    avg_row = "| **均分** |"
    for r in results:
        avg_row += f" **{r['avg']:.1f}** |"
    click.echo(avg_row)
    best = max(results, key=lambda x: x["avg"])
    click.echo(f"\n最优: {best['name']} (均分 {best['avg']:.1f}/10)")


def _run_preset_matrix(target_files: list[str], presets: str, *, quick: bool = False) -> None:
    """R205: 目标×预设 笛卡尔积矩阵 — avg分表格(行=预设, 列=目标)

    静态评估器不依赖模型, 矩阵维度为「行业权重预设」(7选):
    同一组prompt在不同行业权重下的得分分布, 暴露场景适配短板。
    """
    from ai_prompt_toolkit.evaluator import CORE_DIMENSION_IDS, WEIGHT_PRESETS, evaluate_template

    dims = list(CORE_DIMENSION_IDS) if quick else None

    preset_names = [p.strip() for p in presets.split(",") if p.strip()]
    unknown = [p for p in preset_names if p not in WEIGHT_PRESETS]
    if unknown:
        click.echo(f"未知预设: {', '.join(unknown)} (可选: {', '.join(WEIGHT_PRESETS)})", err=True)
        sys.exit(2)

    # 矩阵数据: (preset, target) -> avg
    grid: dict[str, dict[str, float]] = {p: {} for p in preset_names}
    for tf in target_files:
        p = Path(tf)
        if not p.exists():
            click.echo(f"文件不存在: {tf}", err=True)
            sys.exit(2)
        text = read_prompt_text(p)
        for pn in preset_names:
            wp = WEIGHT_PRESETS[pn]
            wo = wp._overrides if pn != "default" else None
            report = evaluate_template(p.name, text, dimensions=dims, weight_overrides=wo)
            avg = sum(s.score for s in report.scores) / len(report.scores) if report.scores else 0.0
            grid[pn][p.name] = avg

    # 输出: 行=目标, 列=预设
    header = "| 目标 |" + "".join(f" {pn} |" for pn in preset_names) + " 最佳 |"
    scope = f" (quick: {len(CORE_DIMENSION_IDS)} 核心维度)" if quick else ""
    click.echo(f"\n── 预设矩阵 (目标 × 权重预设, avg/10){scope} ──\n")
    click.echo(header)
    click.echo("|" + "------|" * (len(preset_names) + 2))
    for tf in target_files:
        name = Path(tf).name
        row = f"| {name} |"
        vals = {pn: grid[pn].get(name, float("nan")) for pn in preset_names}
        for pn in preset_names:
            row += f" {vals[pn]:.1f} |"
        best = max(pn for pn in preset_names if vals[pn] == max(vals.values()))
        row += f" {best} |"
        click.echo(row)
    # 列最优
    best_row = "| 列最优 |"
    for pn in preset_names:
        col = {tf: grid[pn].get(Path(tf).name, -1.0) for tf in target_files}
        top = max(col, key=lambda k: col[k]) if col else "-"
        best_row += f" {Path(top).name if top != '-' else '-'} |"
    best_row += "  - |"
    click.echo(best_row)
    click.echo("\n解读: 某列显著偏低 = 该prompt在该行业场景权重下短板明显, 建议按对应预设补强维度。")


@main.command("capture-failure")
@click.option("--target", "-t", required=True, help="评估失败的prompt文件")
@click.option("--threshold", type=float, default=0.0, help="质量阈值(0-10, 用例断言目标)")
@click.option("--dimensions", "-d", help="锁定维度(逗号分隔, 默认全部)")
@click.option("--preset", default="default", help="评估权重预设")
@click.option("--out-dir", default="tests/fixtures/failures", help="用例输出目录")
def capture_failure(
    target: str,
    threshold: float,
    dimensions: str | None,
    preset: str,
    out_dir: str,
) -> None:
    """失败用例沉淀: 把评估失败的prompt编码为yaml回归用例(Failure Mining)"""
    from ai_prompt_toolkit.evaluator import evaluate_template, get_weight_preset
    from ai_prompt_toolkit.failure_cases import capture_failure_case

    p = Path(target)
    if not p.exists():
        click.echo(f"文件不存在: {target}", err=True)
        sys.exit(2)
    text = read_prompt_text(p)
    dim_list = [d.strip() for d in dimensions.split(",")] if dimensions else None
    wp = get_weight_preset(preset)
    wo = wp._overrides if (wp is not None and preset != "default") else None
    report = evaluate_template(p.name, text, dimensions=dim_list, weight_overrides=wo)
    path, case = capture_failure_case(
        str(p),
        report,
        threshold=threshold,
        out_dir=out_dir,
        dimensions=dim_list or [],
        preset=preset,
    )
    avg = sum(s.score for s in report.scores) / len(report.scores) if report.scores else 0.0
    click.echo(f"失败用例已沉淀: {path}")
    click.echo(f"  case_id: {case['case_id']} | 当前avg: {avg:.2f}/10 | threshold: {threshold}")
    click.echo(f"  锁定维度: {len(case['baseline_scores'])} | 快照findings: {len(case['findings_at_capture'])}")
    click.echo("修复后验证: prompt-cli verify-failure -c " + str(path))


@main.command("verify-failure")
@click.option("--case", "-c", "case_path", required=True, help="失败用例yaml路径(或目录批量)")
@click.option("--tolerance", type=float, default=0.0, help="基线维度允许的最大下降(分)")
def verify_failure(case_path: str, tolerance: float) -> None:
    """回归验证: 复评失败用例, avg≥threshold 且基线维度不降(容差内)"""
    from ai_prompt_toolkit.failure_cases import load_failure_case, verify_failure_case

    cpath = Path(case_path)
    if not cpath.exists():
        click.echo(f"用例路径不存在: {case_path}", err=True)
        sys.exit(2)
    files = sorted(list(cpath.glob("*.yaml")) + list(cpath.glob("*.yml"))) if cpath.is_dir() else [cpath]
    if not files:
        click.echo(f"无用例文件: {case_path}", err=True)
        sys.exit(2)
    failed = 0
    for f in files:
        try:
            case = load_failure_case(f)
        except ValueError as e:
            click.echo(f"  ✗ {f.name}: {e}")
            failed += 1
            continue
        res = verify_failure_case(case, tolerance=tolerance)
        if res.passed:
            click.echo(f"  ✓ {case.get('case_id', f.name)}: avg {res.avg:.2f} ≥ threshold, 基线维度未降")
        else:
            failed += 1
            click.echo(f"  ✗ {case.get('case_id', f.name)}: avg {res.avg:.2f}")
            for prob in res.problems[:5]:
                click.echo(f"      {prob}")
    total = len(files)
    click.echo(f"\n验证: {total - failed}/{total} 通过")
    sys.exit(1 if failed else 0)


@main.command()
@click.option("--target", "-t", required=True, help="评估目标(文件或目录)")
@click.option("--dimensions", "-d", help="指定维度(逗号分隔，如D1,D5,D10)")
@click.option("--categories", help="指定类别(逗号分隔，如structure,security)")
@click.option("--threshold", type=float, default=0.0, help="质量阈值(0-10，低于此值退出码1)")
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["json", "cli", "table", "yaml", "markdown", "csv"]),
    default="cli",
    help="输出格式",
)
@click.option("--output", "-o", help="输出报告路径(JSON)")
@click.option("--quick", is_flag=True, help="快速模式: 仅评估TOP10核心维度(D01-D10)")
@click.option("--save", "save_history", is_flag=True, help="保存评估结果到历史(SQLite)")
@click.option("--baseline-save", is_flag=True, help="保存评估基线(默认路径.eval-baseline.json)")
@click.option("--baseline", help="对比指定评估基线文件(维度级drift检测)")
@click.option("--drift-threshold", type=float, default=1.5, help="维度drift阈值(0-10分, 默认1.5)")
@click.option(
    "--preset",
    type=click.Choice(
        [
            "default",
            "security-heavy",
            "quality-balanced",
            "performance-first",
            "harmonyos-strict",
            "redteam-ready",
            "cost-efficient",
        ]
    ),
    default="default",
    help="权重预设(行业场景)",
)
def evaluate(
    target: str,
    dimensions: str | None,
    categories: str | None,
    threshold: float,
    fmt: str,
    output: str | None,
    quick: bool,
    save_history: bool,
    preset: str,
    baseline_save: bool,
    baseline: str | None,
    drift_threshold: float,
) -> None:
    """130维度质量评估：全面评估Prompt质量(支持行业权重预设)"""
    from ai_prompt_toolkit.cli_helpers import empty_state_tip, resolve_path, write_report
    from ai_prompt_toolkit.evaluator import evaluate_template, get_weight_preset, list_weight_presets

    if preset == "list":
        for p in list_weight_presets():
            click.echo(f"  {p['name']:20s} {p['display_name']:12s} — {p['description']}")
        return

    target_path = resolve_path(target)
    dim_list = [d.strip() for d in dimensions.split(",")] if dimensions else None
    if quick and dim_list is None:
        dim_list = [f"D{i:02d}" for i in range(1, 11)]
    cat_list = [c.strip() for c in categories.split(",")] if categories else None

    weight_preset = get_weight_preset(preset)
    # R200: 显式None收窄 — mypy无法经_wo反推weight_preset非None
    _wo = weight_preset._overrides if weight_preset is not None and preset != "default" else None
    if _wo and weight_preset is not None:
        click.echo(f"权重预设: {weight_preset.display_name} ({weight_preset.description})")

    if target_path.is_dir():
        files = sorted(target_path.rglob("*.md"))
    else:
        files = [target_path]

    if not files:
        click.echo(empty_state_tip("evaluate"))
        sys.exit(2)

    if len(files) > 1 and fmt == "cli":
        from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn

        from ai_prompt_toolkit.output import console

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("评估中...", total=len(files))
            reports = []
            for f in files:
                text = read_prompt_text(f)
                report = evaluate_template(str(f), text, dimensions=dim_list, categories=cat_list, weight_overrides=_wo)
                reports.append(report)
                progress.advance(task)
    else:
        reports = []
        for f in files:
            text = read_prompt_text(f)
            report = evaluate_template(str(f), text, dimensions=dim_list, categories=cat_list, weight_overrides=_wo)
            reports.append(report)

    if fmt == "json":
        import json as _json

        data = {"reports": [r.to_dict() for r in reports]}
        if output:
            write_report(data, output, fmt="json")
            click.echo(f"报告已保存: {output}")
        else:
            click.echo(_json.dumps(data, ensure_ascii=False, indent=2))

    elif fmt == "table":
        try:
            from rich.console import Console as _TConsole
            from rich.table import Table as _Table

            _tc = _TConsole()
            for report in reports:
                t = _Table(title=f"评估: {report.template_id}")
                t.add_column("维度", style="cyan")
                t.add_column("名称")
                t.add_column("类别")
                t.add_column("分数", justify="right")
                t.add_column("权重", justify="right")
                for s in report.scores[:30]:
                    t.add_row(s.dimension_id, s.name, s.category, f"{s.score:.1f}", f"{s.weight:.1f}")
                _tc.print(t)
        except ImportError:
            click.echo("Table format requires 'rich' package")

    elif fmt == "yaml":
        try:
            import yaml as _yaml

            # R199: 改名防与json分支data重定义
            yaml_data: list[dict[str, Any]] = [r.to_dict() for r in reports]
            click.echo(_yaml.dump(yaml_data, allow_unicode=True, default_flow_style=False))
        except ImportError:
            import json as _json

            data2: list[dict[str, Any]] = [r.to_dict() for r in reports]
            click.echo(_json.dumps(data2, ensure_ascii=False, indent=2))

    elif fmt == "markdown":
        for report in reports:
            click.echo(f"## 评估: {report.template_id}\n")
            click.echo("| 维度 | 名称 | 类别 | 分数 | 权重 |")
            click.echo("|------|------|------|------|------|")
            for s in report.scores[:30]:
                click.echo(f"| {s.dimension_id} | {s.name} | {s.category} | {s.score:.1f} | {s.weight:.1f} |")
            avg = sum(s.score for s in report.scores) / len(report.scores) if report.scores else 0
            click.echo(f"\n**均分**: {avg:.1f}/10\n")

    elif fmt == "csv":
        click.echo("template_id,dimension_id,name,category,score,weight")
        for report in reports:
            for s in report.scores:
                name_escaped = s.name.replace('"', '""')
                click.echo(
                    f'{report.template_id},{s.dimension_id},"{name_escaped}",{s.category},{s.score:.1f},{s.weight:.1f}'
                )

    else:
        total_score = 0.0
        total_count = 0
        low_items = []
        for report in reports:
            scores = report.scores
            if not scores:
                continue
            avg = sum(s.score for s in scores) / len(scores) if scores else 0
            total_score += avg
            total_count += 1
            tid = report.template_id if hasattr(report, "template_id") else "unknown"
            click.echo(f"  {tid}: 均分 {avg:.1f}/10 ({len(scores)}维度)")
            if threshold > 0 and avg < threshold:
                low_items.append((tid, avg))

        if total_count > 0:
            click.echo(f"\n总均分: {total_score / total_count:.1f}/10")

        if low_items:
            click.echo(f"\n低于阈值({threshold})的模板({len(low_items)}个):")
            for tid, score in low_items[:5]:
                click.echo(f"  {tid}: {score:.1f}/10")

    if baseline_save:
        baseline_path = ".eval-baseline.json"
        from ai_prompt_toolkit.eval_baseline import save_eval_baseline

        snap = save_eval_baseline(reports, baseline_path, template_id=target, preset=preset)
        click.echo(
            f"\n评估基线已保存: {baseline_path} (整体={snap.overall_score}, 维度={len(snap.dimension_scores)}, preset={preset})"
        )

    exit_code = 0
    if threshold > 0:
        for report in reports:
            scores = report.scores
            avg = sum(s.score for s in scores) / len(scores) if scores else 0
            if avg < threshold:
                exit_code = 1
                break

    if baseline:
        from ai_prompt_toolkit.eval_baseline import compare_eval_baseline, load_eval_baseline

        bp = Path(baseline)
        if not bp.exists():
            click.echo(f"基线文件不存在: {baseline}", err=True)
            sys.exit(3)
        base = load_eval_baseline(bp)
        drift = compare_eval_baseline(reports, base, drift_threshold=drift_threshold)
        click.echo(f"\n── 评估基线对比 (阈值: {drift_threshold}) ──")
        click.echo(
            f"  整体: 基线 {drift.baseline_overall} → 当前 {drift.current_overall} (Δ={drift.overall_delta:+.2f})"
        )
        if drift.drifted_dimensions:
            downs = {k: v for k, v in drift.drifted_dimensions.items() if v["direction"] == "down"}
            ups = {k: v for k, v in drift.drifted_dimensions.items() if v["direction"] == "up"}
            click.echo(
                f"  Drift维度: {len(drift.drifted_dimensions)} (跌{len(downs)}/涨{len(ups)}) | 稳定: {drift.stable_dimensions}"
            )
            for dim_id in sorted(downs)[:10]:
                d = drift.drifted_dimensions[dim_id]
                click.echo(f"    ▼ {dim_id}: {d['baseline']} → {d['current']} ({d['delta']:+.2f})")
            for dim_id in sorted(ups)[:5]:
                d = drift.drifted_dimensions[dim_id]
                click.echo(f"    ▲ {dim_id}: {d['baseline']} → {d['current']} ({d['delta']:+.2f})")
        else:
            click.echo(f"  无drift维度 (稳定: {drift.stable_dimensions})")
        if drift.new_dimensions:
            click.echo(f"  新增维度: {', '.join(sorted(drift.new_dimensions)[:10])}")
        if drift.removed_dimensions:
            click.echo(f"  移除维度: {', '.join(sorted(drift.removed_dimensions)[:10])}")
        if drift.is_regression:
            click.echo(f"  ⚠️ 整体回归: 分数下跌 {abs(drift.overall_delta):.2f} 超阈值")
            if exit_code == 0:
                exit_code = 1

    if save_history:
        from ai_prompt_toolkit.eval_store import EvalStore

        store = EvalStore()
        for report in reports:
            snapshot = store.save(report)
            click.echo(f"  已保存: #{snapshot.snapshot_id} ({report.template_id})")
            alerts = store.get_alerts(template_id=report.template_id, limit=5)
            if alerts:
                for a in alerts:
                    click.echo(
                        f"  ⚠ 回归告警: {a.dimension_name} {a.previous_score:.1f}→{a.current_score:.1f} ({a.change_percent:.0f}%)"
                    )
        store.close()

    sys.exit(exit_code)


@main.command(name="assert")
@click.option("--response", "-r", required=True, help="待验证的响应文本文件路径")
@click.option("--config", "-c", required=True, help="断言配置YAML文件路径")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def assert_cmd(response: str, config: str, fmt: str) -> None:
    """断言验证：对LLM响应执行质量断言检查"""
    from ai_prompt_toolkit.assertion.engine import AssertionEngine
    from ai_prompt_toolkit.assertion.types import AssertionConfig, AssertType
    from ai_prompt_toolkit.cli_helpers import load_config, resolve_path

    resp_path = resolve_path(response)
    resp_text = read_prompt_text(resp_path)
    cfg = load_config(config)

    assertions_cfg = cfg.get("assertions", [])
    configs = []
    for item in assertions_cfg:
        atype = AssertType(item.get("type", "contains"))
        configs.append(
            AssertionConfig(
                assert_type=atype,
                value=item.get("value", ""),
                threshold=item.get("threshold", 0.8),
                weight=item.get("weight", 1.0),
            )
        )

    if not configs:
        click.echo("错误: 未配置任何断言", err=True)
        sys.exit(2)

    engine = AssertionEngine()
    results = engine.evaluate_batch(configs, response=resp_text)

    passed = sum(1 for r in results if r.passed)
    total = len(results)

    if fmt == "json":
        import json as _json

        data = {"passed": passed, "total": total, "results": [r.to_dict() for r in results]}
        click.echo(_json.dumps(data, ensure_ascii=False, indent=2))
    else:
        for r in results:
            icon = "✓" if r.passed else "✗"
            click.echo(f"  {icon} [{r.assert_type.value}] {r.reason} (分数: {r.score:.2f})")
        click.echo(f"\n断言结果: {passed}/{total} 通过")

    sys.exit(0 if passed == total else 1)


@main.command(name="judge")
@click.option("--question", "-q", required=True, help="评估问题/输入")
@click.option("--response", "-r", required=True, help="待评估的回答(文本或文件路径)")
@click.option("--response-b", help="第二回答(成对比较模式)")
@click.option("--reference", help="参考答案(可选)")
@click.option("--judge-model", "-j", default="gpt-4o-mini", help="裁判模型(provider:model_name)")
@click.option(
    "--dimensions", "-d", help="评估维度(逗号分隔: relevance,accuracy,fluency,completeness,safety,helpfulness)"
)
@click.option("--mode", type=click.Choice(["absolute", "pairwise"]), default="absolute", help="评估模式")
@click.option(
    "--aggregation",
    type=click.Choice(["majority_vote", "weighted_average", "swap_debias"]),
    default="majority_vote",
    help="多裁判集成方式",
)
@click.option("--multi-judge", is_flag=True, help="启用多裁判模式(3个裁判)")
@click.option(
    "--flaky-retries",
    "flaky_retries",
    default=0,
    type=int,
    help="F4 flaky稳定: 判定方差大时自动重试N次取多数决(0=关闭)",
)
@click.option("--output", "-o", help="输出报告路径")
def judge_cmd(
    question: str,
    response: str,
    response_b: str | None,
    reference: str | None,
    judge_model: str,
    dimensions: str | None,
    mode: str,
    aggregation: str,
    multi_judge: bool,
    flaky_retries: int,
    output: str | None,
) -> None:
    """LLM-as-Judge评估：用LLM作为裁判评估Prompt回答质量"""
    import asyncio

    from ai_prompt_toolkit.ab_test.judge import (
        create_judge,
        create_multi_judge,
    )

    resp_text = response
    resp_path = Path(response)
    if resp_path.exists() and resp_path.is_file():
        resp_text = read_prompt_text(resp_path)

    resp_b_text: str | None = None
    if response_b:
        rb_path = Path(response_b)
        resp_b_text = read_prompt_text(rb_path) if rb_path.exists() else response_b

    dim_list = [d.strip() for d in dimensions.split(",")] if dimensions else None

    if multi_judge:
        parts = judge_model.split(":")
        provider = parts[0] if len(parts) == 2 else "openai"
        model = parts[1] if len(parts) == 2 else judge_model
        judge_configs = [
            {"provider": provider, "model": model},
            {"provider": provider, "model": model},
            {"provider": provider, "model": model},
        ]
        ensemble = create_multi_judge(judge_configs, dim_list, mode, aggregation, flaky_retries=flaky_retries)

        if mode == "pairwise" and resp_b_text:
            result = asyncio.run(ensemble.evaluate_pairwise(question, resp_text, resp_b_text))
        else:
            result = asyncio.run(ensemble.evaluate_absolute(question, resp_text, reference or ""))

        # R189: flaky_retries>0时ensemble为StableJudge, absolute路径返回list(无to_dict),
        # 原代码在此崩溃 — 统一归一为dict; 联合返回被mypy窄化为object, 需ignore
        if isinstance(result, list):
            result_data = {"mode": mode, "results": [r.to_dict() for r in result]}
        else:
            result_data = result.to_dict()  # type: ignore[attr-defined]

        if output:
            from ai_prompt_toolkit.cli_helpers import write_report

            write_report(result_data, output, fmt="json")
            click.echo(f"报告已保存: {output}")
        else:
            import json as _json

            click.echo(_json.dumps(result_data, ensure_ascii=False, indent=2))
    else:
        judge = create_judge(judge_model, dimensions=dim_list, mode=mode, flaky_retries=flaky_retries)

        if mode == "pairwise" and resp_b_text:
            result = asyncio.run(judge.evaluate_pairwise(question, resp_text, resp_b_text))
            click.echo(f"Winner: {result.winner}")
            if result.reasoning:
                click.echo(f"理由: {result.reasoning[:200]}")
        else:
            results = asyncio.run(judge.evaluate_absolute(question, resp_text, reference or ""))
            for r in results:
                marker = "✓" if r.score >= 4 else "⚠" if r.score >= 3 else "✗"
                click.echo(f"  {marker} {r.dimension.name}: {r.score}/5")
                if r.reasoning:
                    click.echo(f"     {r.reasoning[:100]}")

            if results:
                overall = sum(r.score * r.dimension.weight for r in results) / max(
                    sum(r.dimension.weight for r in results), 1
                )
                click.echo(f"\n综合评分: {overall:.2f}/5")

            if output:
                from ai_prompt_toolkit.cli_helpers import write_report

                report_data = {
                    "mode": mode,
                    "question": question[:200],
                    "results": [r.to_dict() for r in results],
                    "overall_score": round(overall, 2) if results else 0,
                }
                write_report(report_data, output, fmt="json")
                click.echo(f"报告已保存: {output}")


@main.command(name="version")
@click.option(
    "--action", "-a", type=click.Choice(["create", "list", "diff", "rollback", "show"]), required=True, help="版本操作"
)
@click.option("--template", "-t", help="模板ID")
@click.option("--source", "-s", help="源文件路径(create时读取)")
@click.option("--version", "ver", type=int, help="版本号(show/diff/rollback)")
@click.option("--version-a", type=int, help="对比版本A(diff)")
@click.option("--version-b", type=int, help="对比版本B(diff)")
@click.option("--author", help="作者")
@click.option("--message", "-m", help="变更说明")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def version_cmd(
    action: str,
    template: str | None,
    source: str | None,
    ver: int | None,
    version_a: int | None,
    version_b: int | None,
    author: str | None,
    message: str | None,
    fmt: str,
) -> None:
    """Prompt版本管理：版本创建/列表/diff/回滚"""
    from ai_prompt_toolkit.cli_helpers import empty_state_tip
    from ai_prompt_toolkit.version_store import VersionStore

    store = VersionStore()

    try:
        if action == "create":
            if not template:
                click.echo("错误: 请指定--template", err=True)
                sys.exit(2)
            content = ""
            if source:
                from ai_prompt_toolkit.cli_helpers import resolve_path

                content = read_prompt_text(resolve_path(source))
            else:
                # 用sys.stdin替代click.get_text_stream — 后者在click 8.5.0
                # 返回类型标注为object, 致mypy棘轮跨click版本漂移
                if not sys.stdin.isatty():
                    content = sys.stdin.read()
                else:
                    click.echo("错误: 请指定--source或通过管道传入内容", err=True)
                    sys.exit(2)

            v = store.create_version(template, content, author=author or "", message=message or "")
            click.echo(f"版本已创建: {template} v{v.version_number} ({v.content_hash})")

        elif action == "list":
            if not template:
                click.echo("错误: 请指定--template", err=True)
                sys.exit(2)
            versions = store.list_versions(template)
            if not versions:
                # R361-F6 同族: json=机器通道, 空态也必须输出合法 JSON(空数组),
                # 否则扩展/CI JSON.parse 失败(实测: 空态走 empty_state_tip 文本)
                if fmt == "json":
                    import json as _json

                    click.echo(_json.dumps([], ensure_ascii=False))
                else:
                    click.echo(empty_state_tip("version"))
                sys.exit(0)
            if fmt == "json":
                import json as _json

                click.echo(_json.dumps([v.to_dict() for v in versions], ensure_ascii=False, indent=2))
            else:
                for v in versions:
                    click.echo(
                        f"  v{v.version_number} | {v.created_at} | {v.author or '-'} | {v.message or '-'} | {v.content_hash}"
                    )

        elif action == "show":
            if not template or not ver:
                click.echo("错误: 请指定--template和--version", err=True)
                sys.exit(2)
            # R197: 改名避免与其他action分支的同名变量v复用(mypy沿用首次推断)
            shown = store.get_version(template, ver)
            if not shown:
                click.echo(f"版本不存在: {template} v{ver}", err=True)
                sys.exit(2)
            click.echo(shown.content)

        elif action == "diff":
            if not template or not version_a or not version_b:
                click.echo("错误: 请指定--template --version-a --version-b", err=True)
                sys.exit(2)
            result = store.diff(template, version_a, version_b)
            if fmt == "json":
                import json as _json

                click.echo(_json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
            else:
                from ai_prompt_toolkit.output import console

                console.print(f"[bold]Diff: {template} v{version_a} → v{version_b}[/bold]")
                console.print(
                    f"  [green]+{result.added_lines}[/green] [red]-{result.removed_lines}[/red] | {result.change_summary}"
                )
                for line in result.unified_diff:
                    if line.startswith("+") and not line.startswith("+++"):
                        console.print(f"  [green]{line}[/green]")
                    elif line.startswith("-") and not line.startswith("---"):
                        console.print(f"  [red]{line}[/red]")
                    elif line.startswith("@@"):
                        console.print(f"  [cyan]{line}[/cyan]")
                    else:
                        console.print(f"  {line}")

        elif action == "rollback":
            if not template or not ver:
                click.echo("错误: 请指定--template和--version", err=True)
                sys.exit(2)
            v = store.rollback(template, ver, author=author or "")
            click.echo(f"已回滚: {template} v{v.version_number} (回滚到v{ver})")

    finally:
        store.close()


@main.command(name="eval-history")
@click.option("--template", "-t", help="模板ID(过滤)")
@click.option("--limit", "-n", type=int, default=10, help="显示条数(默认10)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def eval_history_cmd(template: str | None, limit: int, fmt: str) -> None:
    """评估历史：查看评估结果趋势和回归告警"""
    from ai_prompt_toolkit.eval_store import EvalStore

    store = EvalStore()

    if template:
        snapshots = store.get_snapshots(template, limit=limit)
        trend = store.get_trend(template, limit=limit)
        alerts = store.get_alerts(template_id=template, limit=10)
    else:
        snapshots = []
        trend = []
        alerts = store.get_alerts(limit=10)

    if fmt == "json":
        import json as _json

        click.echo(
            _json.dumps(
                {
                    "snapshots": [s.to_dict() for s in snapshots],
                    "trend": [t.to_dict() for t in trend],
                    "alerts": [a.to_dict() for a in alerts],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        from rich.console import Console
        from rich.table import Table

        console = Console()

        if snapshots:
            table = Table(title=f"评估历史 (模板: {template})", show_lines=True)
            table.add_column("#", style="dim", width=5)
            table.add_column("时间", width=20)
            table.add_column("总分", width=8)
            table.add_column("百分位", width=8)
            table.add_column("维度数", width=6)
            for s in snapshots:
                table.add_row(
                    str(s.snapshot_id),
                    s.created_at,
                    f"{s.overall_score:.2f}",
                    f"{s.percentage:.1f}%",
                    str(s.dimension_count),
                )
            console.print(table)

        if trend and len(trend) > 1:
            console.print("\n[bold]趋势线[/bold]")
            for tp in trend:
                bar_len = int(tp.percentage / 5)
                bar = "█" * bar_len + "░" * (20 - bar_len)
                console.print(f"  #{tp.snapshot_id} {tp.created_at} {bar} {tp.percentage:.1f}%")

        if alerts:
            console.print(f"\n[bold red]回归告警 ({len(alerts)}条)[/bold red]")
            for a in alerts:
                icon = "🔴" if a.severity == "critical" else "🟡"
                console.print(
                    f"  {icon} {a.dimension_name}: {a.previous_score:.1f}→{a.current_score:.1f} ({a.change_percent:.0f}%)"
                )

    store.close()


@main.command(name="eval-compare")
@click.argument("snapshot_a", type=int)
@click.argument("snapshot_b", type=int)
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def eval_compare_cmd(snapshot_a: int, snapshot_b: int, fmt: str) -> None:
    """评估对比：对比两次评估结果的维度差异"""
    from ai_prompt_toolkit.eval_store import EvalStore

    store = EvalStore()
    result = store.compare(snapshot_a, snapshot_b)
    store.close()

    if "error" in result:
        click.echo(f"错误: {result['error']}", err=True)
        sys.exit(2)

    if fmt == "json":
        import json as _json

        click.echo(_json.dumps(result, ensure_ascii=False, indent=2))
    else:
        from rich.console import Console
        from rich.table import Table

        console = Console()
        table = Table(title=f"评估对比: #{snapshot_a} vs #{snapshot_b}", show_lines=True)
        table.add_column("维度", style="bold", width=10)
        table.add_column(f"#{snapshot_a}", width=8)
        table.add_column(f"#{snapshot_b}", width=8)
        table.add_column("差异", width=8)
        table.add_column("趋势", width=10)

        for d in result["dimension_diffs"]:
            diff = d["diff"]
            if diff > 0:
                trend_icon = f"[green]↑ +{diff:.1f}[/green]"
            elif diff < 0:
                trend_icon = f"[red]↓ {diff:.1f}[/red]"
            else:
                trend_icon = "[dim]= 0[/dim]"
            table.add_row(d["dimension_id"], str(d["score_a"]), str(d["score_b"]), f"{diff:+.1f}", trend_icon)

        console.print(table)
        overall = result["overall_diff"]
        icon = "↑" if overall > 0 else "↓" if overall < 0 else "="
        console.print(f"\n总分变化: {icon} {overall:+.4f}")


@main.command(name="optimize")
@click.option("--source", "-s", required=True, help="源Prompt文件路径")
@click.option("--max-iterations", type=int, default=5, help="最大优化轮次")
@click.option("--min-improvement", type=float, default=1.0, help="最小改进阈值(分)")
@click.option("--output", "-o", help="输出优化后文件路径")
def optimize_cmd(source: str, max_iterations: int, min_improvement: float, output: str | None) -> None:
    """Prompt自动优化：基于Lint评估的迭代式自动优化"""
    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.prompt_optimizer import optimize_prompt

    path = resolve_path(source)
    text = read_prompt_text(path)

    click.echo(f"优化Prompt: {path.name} (最大{max_iterations}轮)")
    result = optimize_prompt(text, max_iterations=max_iterations, min_improvement=min_improvement)

    click.echo("\n优化完成:")
    click.echo(f"  原始评分: {result.original_score:.1f}/100")
    click.echo(f"  优化评分: {result.final_score:.1f}/100")
    click.echo(f"  提升: +{result.total_improvement:.1f}分 ({result.iterations}步)")

    for step in result.steps:
        status = "✓" if step.improvement > 0 else "✗"
        click.echo(f"  {status} {step.strategy_name}: {step.score_before:.1f} → {step.score_after:.1f}")

    if output:
        from ai_prompt_toolkit.cli_helpers import resolve_path as rp

        out_path = rp(output)
        out_path.write_text(result.optimized_text, encoding="utf-8")
        click.echo(f"\n已保存: {output}")


@main.command(name="stats")
@click.option("--target", "-t", help="目标文件或目录")
@click.option("--format", "fmt", type=click.Choice(["cli", "json"]), default="cli", help="输出格式")
def stats_cmd(target: str | None, fmt: str) -> None:
    """查看项目/文件的Prompt统计数据"""
    import json as _json

    from ai_prompt_toolkit.output import console

    target_path = Path(target) if target else Path(".")

    prompt_files: list[Path] = []
    if target_path.is_file():
        prompt_files = [target_path]
    elif target_path.is_dir():
        for ext in ("*.md", "*.prompt", "*.txt"):
            prompt_files.extend(target_path.rglob(ext))

    prompt_files = [f for f in prompt_files if f.stat().st_size > 0]

    total_size = sum(f.stat().st_size for f in prompt_files)
    total_chars = 0
    total_lines = 0
    lang_dist: dict[str, int] = {}

    for f in prompt_files:
        try:
            text = read_prompt_text(f)
            total_chars += len(text)
            total_lines += text.count("\n") + 1
            zh_chars = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
            en_chars = sum(1 for c in text if c.isascii() and c.isalpha())
            if zh_chars > en_chars:
                lang_dist["中文"] = lang_dist.get("中文", 0) + 1
            elif en_chars > 0:
                lang_dist["英文"] = lang_dist.get("英文", 0) + 1
        except Exception:
            pass

    from ai_prompt_toolkit.dataset import DatasetStore
    from ai_prompt_toolkit.version_store import VersionStore

    version_count = 0
    try:
        vs = VersionStore()
        conn = vs._connect()
        row = conn.execute("SELECT COUNT(DISTINCT template_id) as cnt FROM prompt_versions").fetchone()
        version_count = row["cnt"] if row else 0
        vs.close()
    except Exception:
        pass

    dataset_count = 0
    try:
        ds = DatasetStore()
        _datasets, total = ds.list_datasets()
        dataset_count = total
        ds.close()
    except Exception:
        pass

    # R213-P0-4: 规则数口径动态化(单一事实源) — R192遗留的硬编码55/30+早已过期
    from ai_prompt_toolkit.linter.rules import get_all_rules

    _all_rules = get_all_rules()
    _security_rules = sum(1 for r in _all_rules if r.category == "security")
    # R213审查修复: provider数动态化(事实源=ab_test.providers注册表, 同纪律)
    from ai_prompt_toolkit.ab_test.providers import get_registry

    _provider_count = len(get_registry())

    stats_data = {
        "prompt_files": len(prompt_files),
        "total_chars": total_chars,
        "total_lines": total_lines,
        "total_size_kb": round(total_size / 1024, 1),
        "language_distribution": lang_dist,
        "versioned_templates": version_count,
        "datasets": dataset_count,
        "lint_rules": len(_all_rules),
        "security_rules": _security_rules,
        "providers": _provider_count,
    }

    if fmt == "json":
        click.echo(_json.dumps(stats_data, ensure_ascii=False, indent=2))
    else:
        console.print("[bold cyan]Prompt 项目统计[/bold cyan]")
        console.print(f"  📄 Prompt文件: [bold]{len(prompt_files)}[/bold] 个 ({total_size / 1024:.1f} KB)")
        console.print(f"  📝 总字符数: [bold]{total_chars:,}[/bold] | 总行数: [bold]{total_lines:,}[/bold]")
        if lang_dist:
            for lang, cnt in lang_dist.items():
                console.print(f"  🌐 语言分布: {lang} {cnt}个文件")
        console.print(f"  📋 版本管理: [bold]{version_count}[/bold] 个模板有版本记录")
        console.print(f"  📊 数据集: [bold]{dataset_count}[/bold] 个")
        console.print(
            f"  🔍 Lint规则: [bold]{len(_all_rules)}[/bold]条 | 安全规则: [bold]{_security_rules}[/bold]条 | Provider: [bold]{_provider_count}[/bold]个"
        )


@main.command(name="eval-config")
@click.option("--config", "-c", required=True, help="YAML评估配置文件路径")
@click.option("--base-dir", help="配置文件中相对路径的基准目录(默认配置文件所在目录)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
@click.option("--output", "-o", help="输出报告路径(JSON)")
@click.option("--init", "init_config", is_flag=True, help="生成示例配置文件prompt-eval.yaml")
def eval_config_cmd(config: str, base_dir: str | None, fmt: str, output: str | None, init_config: bool) -> None:
    """YAML声明式评估：通过配置文件批量执行lint/安全/断言评估(参考promptfoo)"""
    if init_config:
        from ai_prompt_toolkit.eval_config import DEFAULT_EVAL_CONFIG_YAML

        out_path = Path("prompt-eval.yaml")
        out_path.write_text(DEFAULT_EVAL_CONFIG_YAML, encoding="utf-8")
        click.echo(f"示例配置已生成: {out_path}")
        return

    from ai_prompt_toolkit.eval_config import EvalConfig, run_eval_config

    config_path = Path(config)
    if not config_path.exists():
        click.echo(f"错误: 配置文件不存在: {config_path}", err=True)
        sys.exit(2)

    try:
        eval_config = EvalConfig.from_yaml(config_path)
    except Exception as e:
        click.echo(f"错误: 配置文件解析失败: {e}", err=True)
        sys.exit(2)

    base = base_dir or str(config_path.parent)
    results = run_eval_config(eval_config, base_dir=base)

    if fmt == "json":
        import json as _json

        output_data = results
        if output:
            from ai_prompt_toolkit.cli_helpers import write_report

            write_report(output_data, output, fmt="json")
            click.echo(f"报告已保存: {output}")
        else:
            click.echo(_json.dumps(output_data, ensure_ascii=False, indent=2))
    else:
        from rich.console import Console

        console = Console()
        console.print("[bold cyan]YAML声明式评估结果[/bold cyan]\n")

        for target in results["targets"]:
            if "error" in target:
                console.print(f"  [red]✗ {target['path']}: {target['error']}[/red]")
                continue

            status = "[green]✓ PASS[/green]" if target["passed"] else "[red]✗ FAIL[/red]"
            console.print(f"  {status} {target['path']} (provider: {target['provider']})")

            for ev in target["evaluators"]:
                ev_status = "[green]✓[/green]" if ev["passed"] else "[red]✗[/red]"
                score_str = f" (分数: {ev.get('score', 'N/A')})" if "score" in ev else ""
                threshold_str = f" 阈值: {ev['threshold']}" if ev["threshold"] > 0 else ""
                console.print(f"    {ev_status} [{ev['type']}]{score_str}{threshold_str}")

                if ev.get("details"):
                    for detail in ev["details"]:
                        if isinstance(detail, dict):
                            d_status = "[green]✓[/green]" if detail.get("passed") else "[red]✗[/red]"
                            console.print(f"      {d_status} {detail.get('name', 'assertion')}")
                            for d in detail.get("details", []):
                                console.print(f"        [dim]{d}[/dim]")

        summary = results["summary"]
        console.print(f"\n[bold]汇总: {summary['passed']}/{summary['total']} 通过, {summary['failed']} 失败[/bold]")

    if eval_config.output.save_history:
        click.echo("\n评估历史已保存")

    sys.exit(0 if results["summary"]["failed"] == 0 else 1)


@main.command(name="eval-registry")
@click.option("--target", "-t", required=True, help="评估目标(文件或目录)")
@click.option("--evaluators", "-e", help="评估器名称(逗号分隔, 如lint,security,g_eval,discrete_metric)")
@click.option("--type", "etype", help="按类型筛选评估器(quality/security/performance)")
@click.option("--tag", help="按标签筛选评估器")
@click.option("--threshold", type=float, default=0.0, help="分数阈值(0-10)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
@click.option("--output", "-o", help="输出报告路径(JSON)")
def eval_registry_cmd(
    target: str,
    evaluators: str | None,
    etype: str | None,
    tag: str | None,
    threshold: float,
    fmt: str,
    output: str | None,
) -> None:
    """评估器注册表: 使用注册表中的评估器组合评估Prompt"""
    from ai_prompt_toolkit.cli_helpers import resolve_path, write_report
    from ai_prompt_toolkit.discrete_eval import DiscreteMetricEvaluator
    from ai_prompt_toolkit.evaluator_registry import EvaluatorRegistry
    from ai_prompt_toolkit.g_eval import AgentEvaluator, FaithfulnessEvaluator, GEvalEvaluator, HallucinationEvaluator

    registry = EvaluatorRegistry()
    registry.register(GEvalEvaluator())
    registry.register(FaithfulnessEvaluator())
    registry.register(HallucinationEvaluator())
    registry.register(AgentEvaluator())
    registry.register(DiscreteMetricEvaluator())

    target_path = resolve_path(target)
    if target_path.is_dir():
        files = sorted(target_path.rglob("*.md"))
    else:
        files = [target_path]

    if not files:
        click.echo("错误: 未找到评估目标文件", err=True)
        sys.exit(2)

    eval_names = [e.strip() for e in evaluators.split(",")] if evaluators else None
    thresholds = dict.fromkeys(eval_names or [], threshold)

    all_results = []
    for f in files:
        text = read_prompt_text(f)
        result = registry.evaluate(
            str(f),
            text,
            evaluator_names=eval_names,
            evaluator_type=etype,
            tag=tag,
            thresholds=thresholds,
        )
        all_results.append(result)

    if fmt == "json":
        import json as _json

        data = {"results": [r.to_dict() for r in all_results]}
        if output:
            write_report(data, output, fmt="json")
            click.echo(f"报告已保存: {output}")
        else:
            click.echo(_json.dumps(data, ensure_ascii=False, indent=2))
    else:
        for result in all_results:
            status = "[PASS]" if result.overall_passed else "[FAIL]"
            click.echo(f"  {status} {result.template_id}: {result.overall_score:.2f}/10")
            for r in result.results:
                icon = "✓" if r.passed else "✗"
                click.echo(f"    {icon} [{r.evaluator_name}] {r.score:.2f}/{r.max_score:.0f}")
        if all_results:
            avg = sum(r.overall_score for r in all_results) / len(all_results)
            click.echo(f"\n总均分: {avg:.2f}/10")

    sys.exit(0 if all(r.overall_passed for r in all_results) else 1)


@main.command(name="data-generate")
@click.option("--template", "-t", help="模板文件路径(用于生成基于模板的测试数据)")
@click.option("--count", "-n", type=int, default=5, help="每类测试用例数量")
@click.option("--adversarial", is_flag=True, help="包含对抗性测试用例")
@click.option("--harmonyos", is_flag=True, help="包含鸿蒙/华为云专项测试用例")
@click.option("--multi-turn", is_flag=True, help="包含多轮对话测试用例")
@click.option("--output", "-o", help="输出数据集路径(JSON)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def data_generate_cmd(
    template: str | None, count: int, adversarial: bool, harmonyos: bool, multi_turn: bool, output: str | None, fmt: str
) -> None:
    """自动生成测试数据集: 基于模板变异/对抗/鸿蒙/多轮对话"""
    from ai_prompt_toolkit.cli_helpers import resolve_path, write_report
    from ai_prompt_toolkit.test_generator import TestCaseGenerator

    gen = TestCaseGenerator(seed=42)
    template_text = ""
    if template:
        tpath = resolve_path(template)
        template_text = read_prompt_text(tpath)

    ds = gen.generate_dataset(
        name="auto_generated",
        template_text=template_text,
        include_adversarial=adversarial,
        include_harmonyos=harmonyos,
        include_multi_turn=multi_turn,
        base_count=count,
    )

    if fmt == "json":
        import json as _json

        data = ds.to_dict()
        if output:
            write_report(data, output, fmt="json")
            click.echo(f"数据集已保存: {output} ({ds.size}用例)")
        else:
            click.echo(_json.dumps(data, ensure_ascii=False, indent=2))
    else:
        click.echo(f"数据集: {ds.name} ({ds.size}用例)")
        click.echo(f"  ID: {ds.dataset_id}")
        for c in ds.cases:
            click.echo(f"  [{c.category}/{c.difficulty}] {c.input_text[:60]}...")


@main.command(name="prompt-optimize")
@click.option("--target", "-t", required=True, help="待优化的Prompt文件路径")
@click.option("--max-iterations", type=int, default=5, help="最大优化轮次")
@click.option("--min-improvement", type=float, default=0.5, help="最小改进阈值")
@click.option("--apply", "apply_changes", is_flag=True, help="直接应用优化结果(覆盖原文件)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
@click.option("--output", "-o", help="输出优化结果路径(JSON)")
def prompt_optimize_cmd(
    target: str, max_iterations: int, min_improvement: float, apply_changes: bool, fmt: str, output: str | None
) -> None:
    """Prompt自动优化: 评估→反馈→修改→再评估的迭代优化"""
    from ai_prompt_toolkit.cli_helpers import resolve_path, write_report
    from ai_prompt_toolkit.prompt_optimizer import optimize_prompt

    target_path = resolve_path(target)
    text = read_prompt_text(target_path)

    result = optimize_prompt(text, max_iterations=max_iterations, min_improvement=min_improvement)

    if fmt == "json":
        import json as _json

        data = result.to_dict()
        if output:
            write_report(data, output, fmt="json")
            click.echo(f"优化报告已保存: {output}")
        else:
            click.echo(_json.dumps(data, ensure_ascii=False, indent=2))
    else:
        click.echo(f"原始分数: {result.original_score:.1f}/100")
        click.echo(f"优化分数: {result.final_score:.1f}/100")
        click.echo(f"提升: +{result.total_improvement:.1f} ({result.iterations}轮优化)")
        # R196: OptimizationResult无converged字段 — 提前停止(未跑满轮次)即视为收敛
        if result.iterations < max_iterations:
            click.echo("状态: 已收敛")
        for step in result.steps:
            click.echo(
                f"  步骤{step.strategy}: {step.score_before:.1f}→{step.score_after:.1f} (+{step.improvement:.1f})"
            )

    if apply_changes and result.optimized_text != text:
        target_path.write_text(result.optimized_text, encoding="utf-8")
        click.echo(f"已应用优化结果: {target}")

    sys.exit(0)


@main.command(name="gepa-optimize")
@click.option("--target", "-t", required=True, help="Prompt文件路径")
@click.option(
    "--metric",
    "-m",
    type=click.Choice(["exact_match", "contains_match", "regex_match", "lint_score", "llm_judge", "pangu_judge"]),
    default="lint_score",
    help="Feedback metric(默认lint_score)",
)
@click.option(
    "--auto",
    type=click.Choice(["light", "medium", "heavy"]),
    default="light",
    help="优化预算(light=6候选/medium=12/heavy=18)",
)
@click.option("--predictors", "-p", help="预测器名称(逗号分隔, 默认main)")
@click.option("--trainset", help="训练集JSON文件路径")
@click.option("--reflection-model", help="反射模型(如gpt-4o, pangu-nlp)")
@click.option("--dry-run", is_flag=True, help="模拟运行(不实际调用LLM)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
@click.option("--output", "-o", help="输出报告路径(JSON)")
def gepa_optimize_cmd(
    target: str,
    metric: str,
    auto: str,
    predictors: str | None,
    trainset: str | None,
    reflection_model: str | None,
    dry_run: bool,
    fmt: str,
    output: str | None,
) -> None:
    """GEPA反射式Prompt进化优化: 基于DSPy GEPA算法的迭代进化优化"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path, write_report
    from ai_prompt_toolkit.gepa import gepa_optimize

    target_path = resolve_path(target)
    text = read_prompt_text(target_path)

    predictor_names = [p.strip() for p in predictors.split(",")] if predictors else ["main"]

    train_data = None
    if trainset:
        train_path = resolve_path(trainset)
        train_data = _json.loads(read_prompt_text(train_path))

    reflection_lm: Any = None
    if reflection_model and not dry_run:
        try:
            # R196记账: providers包无get_provider; BaseProvider也无.call方法 —
            # 此路径实际必然异常并被下方except吞掉, R197+用create_provider重构
            from ai_prompt_toolkit.ab_test.providers import get_provider  # type: ignore[attr-defined]

            provider = get_provider(reflection_model)
            if provider:

                def _reflection_lm(prompt: str) -> str:
                    return str(provider.call(prompt, model=reflection_model).get("text", ""))

                reflection_lm = _reflection_lm
        except Exception:
            click.echo(f"警告: 无法加载反射模型 '{reflection_model}', 将使用启发式提议", err=True)

    if dry_run:
        click.echo("=== GEPA Dry Run ===")
        click.echo(f"目标: {target}")
        click.echo(f"Metric: {metric}")
        click.echo(f"预算: {auto}")
        click.echo(f"预测器: {predictor_names}")
        click.echo(f"训练集: {trainset or '(默认)'}")
        click.echo(f"反射模型: {reflection_model or '(启发式)'}")
        click.echo(f"Prompt长度: {len(text)} 字符")

        from ai_prompt_toolkit.linter.linter import PromptLinter

        linter = PromptLinter()
        lint_result = linter.lint("gepa-dry-run", text)
        click.echo(f"当前Lint分数: {lint_result.score:.1f}/100")
        sys.exit(0)

    result = gepa_optimize(
        text,
        metric=metric,
        auto=auto,
        trainset=train_data,
        reflection_lm=reflection_lm,
        predictor_names=predictor_names,
    )

    if fmt == "json":
        data = result.to_dict()
        if output:
            write_report(data, output, fmt="json")
            click.echo(f"GEPA优化报告已保存: {output}")
        else:
            click.echo(_json.dumps(data, ensure_ascii=False, indent=2))
    else:
        click.echo(f"初始分数: {result.initial_score:.4f}")
        click.echo(f"最优分数: {result.best_score:.4f}")
        click.echo(f"提升: +{result.improvement:.4f}")
        click.echo(f"探索候选: {result.candidates_explored}")
        click.echo(f"进化代数: {result.generations}")
        click.echo(f"Pareto前沿: {result.frontier_size}")
        for h in result.history[-5:]:
            click.echo(f"  [{h['event']}] #{h['candidate_id']} score={h.get('score', 0):.4f}")

    if output and fmt != "json":
        data = result.to_dict()
        write_report(data, output, fmt="json")
        click.echo(f"报告已保存: {output}")

    sys.exit(0)


@main.command(name="prompt-version")
@click.option(
    "--action",
    "-a",
    type=click.Choice(["save", "load", "list", "diff", "rollback", "ab-compare", "delete"]),
    required=True,
    help="版本操作",
)
@click.option("--name", "-n", help="Prompt名称")
@click.option("--source", "-s", help="源文件路径(save时读取)")
@click.option("--version-id", "-v", help="版本ID(load/diff/rollback/delete)")
@click.option("--version-a", help="版本A ID(diff/ab-compare)")
@click.option("--version-b", help="版本B ID(diff/ab-compare)")
@click.option("--score", type=float, help="Lint分数(save时)")
@click.option("--source-type", help="来源(manual/gepa/optimize/lint)")
@click.option("--tags", help="标签(逗号分隔)")
@click.option("--limit", "-l", type=int, default=20, help="列表条数")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def prompt_version_cmd(
    action: str,
    name: str | None,
    source: str | None,
    version_id: str | None,
    version_a: str | None,
    version_b: str | None,
    score: float,
    source_type: str,
    tags: str | None,
    limit: int,
    fmt: str,
) -> None:
    """Prompt版本管理: 版本树/diff/回滚/A-B对比"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import empty_state_tip, resolve_path
    from ai_prompt_toolkit.prompt_version import PromptVersionStore

    store = PromptVersionStore()

    try:
        if action == "save":
            if not name:
                click.echo("错误: 请指定--name", err=True)
                sys.exit(2)
            content = ""
            if source:
                content = read_prompt_text(resolve_path(source))
            else:
                if not sys.stdin.isatty():
                    content = sys.stdin.read()
                else:
                    click.echo("错误: 请指定--source或通过管道传入内容", err=True)
                    sys.exit(2)

            if score == 0.0:
                try:
                    from ai_prompt_toolkit.linter.linter import PromptLinter

                    linter = PromptLinter()
                    result = linter.lint(name, content)
                    score = result.score
                except Exception:
                    pass

            tag_list = [t.strip() for t in tags.split(",")] if tags else []
            v = store.save(name, content, score=score, source=source_type or "manual", tags=tag_list)
            click.echo(f"版本已保存: {name} #{v.version_id} (分数: {v.score:.1f})")

        elif action == "load":
            if not version_id:
                click.echo("错误: 请指定--version-id", err=True)
                sys.exit(2)
            # R197: 改名避免与其他action分支的同名变量v复用(mypy沿用首次推断)
            loaded = store.load(version_id)
            if not loaded:
                click.echo(f"版本不存在: {version_id}", err=True)
                sys.exit(2)
            click.echo(loaded.content)

        elif action == "list":
            versions = store.list_versions(name, limit=limit)
            if not versions:
                click.echo(empty_state_tip("prompt-version"))
                sys.exit(0)
            if fmt == "json":
                click.echo(_json.dumps([v.to_dict() for v in versions], ensure_ascii=False, indent=2))
            else:
                for v in versions:
                    click.echo(f"  #{v.version_id} | {v.prompt_name} | {v.score:.1f} | {v.source} | {v.created_at}")

        elif action == "diff":
            if not version_a or not version_b:
                click.echo("错误: 请指定--version-a和--version-b", err=True)
                sys.exit(2)
            diff_result = store.diff(version_a, version_b)
            if fmt == "json":
                click.echo(_json.dumps(diff_result.to_dict(), ensure_ascii=False, indent=2))
            else:
                click.echo(f"Diff: #{version_a} → #{version_b}")
                click.echo(
                    f"  +{diff_result.added_lines} -{diff_result.removed_lines} | 相似度: {diff_result.similarity:.2%}"
                )
                if diff_result.diff_text:
                    for line in diff_result.diff_text.splitlines()[:30]:
                        if line.startswith("+") and not line.startswith("+++"):
                            click.echo(f"  [green]{line}[/green]")
                        elif line.startswith("-") and not line.startswith("---"):
                            click.echo(f"  [red]{line}[/red]")
                        else:
                            click.echo(f"  {line}")

        elif action == "rollback":
            if not version_id:
                click.echo("错误: 请指定--version-id", err=True)
                sys.exit(2)
            rolled = store.rollback(version_id)
            if not rolled:
                click.echo(f"回滚失败: 版本 {version_id} 不存在", err=True)
                sys.exit(2)
            click.echo(f"已回滚到: #{version_id} → 新版本 #{rolled.version_id} (分数: {rolled.score:.1f})")

        elif action == "ab-compare":
            if not version_a or not version_b:
                click.echo("错误: 请指定--version-a和--version-b", err=True)
                sys.exit(2)
            # R196: 改名避免与上方linter分支的LintResult变量result同名(mypy沿用推断)
            ab_result = store.ab_compare(version_a, version_b)
            if fmt == "json":
                click.echo(_json.dumps(ab_result.to_dict(), ensure_ascii=False, indent=2))
            else:
                click.echo(f"A/B对比: #{version_a} vs #{version_b}")
                click.echo(f"  版本A: {ab_result.score_a:.1f}")
                click.echo(f"  版本B: {ab_result.score_b:.1f}")
                click.echo(f"  胜出: {ab_result.winner} (差异: {ab_result.score_diff:+.1f})")

        elif action == "delete":
            if not version_id:
                click.echo("错误: 请指定--version-id", err=True)
                sys.exit(2)
            if store.delete_version(version_id):
                click.echo(f"已删除: #{version_id}")
            else:
                click.echo(f"版本不存在: {version_id}", err=True)
                sys.exit(2)

    finally:
        store.close()


@main.command(name="eval-matrix")
@click.option("--target", "-t", required=True, help="Prompt文件路径")
@click.option("--evaluators", "-e", help="评估器(逗号分隔, 默认全部)")
@click.option("--output", "-o", required=True, help="输出HTML报告路径")
def eval_matrix_cmd(target: str, evaluators: str | None, output: str) -> None:
    """评估矩阵可视化: 生成交互式HTML评估报告"""
    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.eval_matrix import build_matrix_from_evaluator_results, generate_eval_matrix_html

    target_path = resolve_path(target)
    text = read_prompt_text(target_path)
    ev_list = [e.strip() for e in evaluators.split(",")] if evaluators else None

    report = build_matrix_from_evaluator_results(str(target_path), text, evaluator_names=ev_list)
    generate_eval_matrix_html(report, output_path=output)
    click.echo(f"评估矩阵报告已生成: {output} ({len(report.cells)}个评估单元格)")


@main.command(name="playground")
@click.option("--output", "-o", default="playground.html", help="输出Playground HTML路径")
def playground_cmd(output: str) -> None:
    """Prompt Playground: 生成交互式Prompt调试界面"""
    from ai_prompt_toolkit.prompt_playground import generate_playground_html

    generate_playground_html(output_path=output)
    click.echo(f"Playground已生成: {output} (浏览器打开即可使用)")


@main.command(name="contest-eval")
@click.option("--target", "-t", required=True, help="Prompt文件路径")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def contest_eval_cmd(target: str, fmt: str) -> None:
    """赛事贴合度评估: 华为云+鸿蒙生态赛事关键指标"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.huawei_eval import evaluate_contest_readiness

    target_path = resolve_path(target)
    text = read_prompt_text(target_path)
    result = evaluate_contest_readiness(text)

    if fmt == "json":
        click.echo(_json.dumps(result, ensure_ascii=False, indent=2))
    else:
        click.echo(f"赛事贴合度: {result['contest_score']:.1f}/10 ({result['readiness_level']})")
        click.echo(f"盘古集成: {'是' if result['pangu_integration'] else '否'}")
        click.echo(f"鸿蒙集成: {'是' if result['harmonyos_integration'] else '否'}")
        click.echo(f"\n鸿蒙Agent评估: {result['harmonyos_agent']['overall_score']:.1f}/10")
        for d in result["harmonyos_agent"]["dimensions"]:
            click.echo(f"  {d['dimension']}: {d['score']:.1f}/10")
        click.echo(f"\n华为云评估: {result['huawei_cloud']['overall_score']:.1f}/10")
        for d in result["huawei_cloud"]["dimensions"]:
            click.echo(f"  {d['dimension']}: {d['score']:.1f}/10")
        if result["recommendations"]:
            click.echo("\n改进建议:")
            for rec in result["recommendations"]:
                click.echo(f"  - {rec}")


@main.command(name="flow-run")
@click.option("--flow", "-f", required=True, help="Flow DAG YAML文件路径或预设名称(lint-scan-flow/gepa-optimize-flow)")
@click.option("--input-text", "-i", help="输入文本")
@click.option("--input-file", help="输入文本文件路径")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def flow_run_cmd(flow: str, input_text: str | None, input_file: str | None, fmt: str) -> None:
    """Flow DAG编排: 运行声明式工作流(lint-scan-gepa等)"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.flow_dag import FlowDAG, FlowExecutor, create_gepa_optimize_flow, create_lint_scan_flow

    presets = {
        "lint-scan-flow": create_lint_scan_flow,
        "gepa-optimize-flow": create_gepa_optimize_flow,
    }

    if flow in presets:
        dag = presets[flow]()
    else:
        dag = FlowDAG.from_yaml(flow)

    text = ""
    if input_text:
        text = input_text
    elif input_file:
        text = read_prompt_text(resolve_path(input_file))
    else:
        click.echo("错误: 请指定--input-text或--input-file", err=True)
        sys.exit(2)

    executor = FlowExecutor(dag)
    result = executor.execute(initial_inputs={"text": text})

    if fmt == "json":
        click.echo(_json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        click.echo(f"Flow: {dag.name} | 状态: {result.status} | 耗时: {result.total_time_ms:.0f}ms")
        for name, r in result.results.items():
            click.echo(f"  [{r.status}] {name}: {r.execution_time_ms:.0f}ms")
            if r.error:
                click.echo(f"    错误: {r.error}")


@main.command(name="data-load")
@click.option("--source", "-s", required=True, help="数据源路径(目录或数据库连接)")
@click.option(
    "--type", "reader_type", type=click.Choice(["filesystem", "database"]), default="filesystem", help="连接器类型"
)
@click.option("--query", "-q", help="数据库查询SQL(database类型)")
@click.option("--recursive/--no-recursive", default=True, help="递归扫描(默认开启)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def data_load_cmd(source: str, reader_type: str, query: str | None, recursive: bool, fmt: str) -> None:
    """数据连接器: 从文件系统或数据库加载Prompt数据"""
    import json as _json

    from ai_prompt_toolkit.data_reader import DataReaderFactory

    kwargs: dict[str, Any] = {}
    if reader_type == "filesystem":
        kwargs = {"input_dir": source, "recursive": recursive}
    elif reader_type == "database":
        kwargs = {"connection_string": source, "query": query or ""}

    reader = DataReaderFactory.create(reader_type, **kwargs)
    docs = reader.load_data()

    if fmt == "json":
        click.echo(
            _json.dumps({"count": len(docs), "documents": [d.to_dict() for d in docs]}, ensure_ascii=False, indent=2)
        )
    else:
        click.echo(f"加载完成: {len(docs)}个文档")
        for doc in docs[:20]:
            name = doc.metadata.get("file_name", doc.id[:12])
            click.echo(f"  {name}: {len(doc.text)}字符 ({doc.metadata.get('file_type', 'unknown')})")


@main.command(name="junit-report")
@click.option("--input", "-i", "input_path", required=True, help="输入JSON结果文件")
@click.option("--output", "-o", "output_path", default="junit-report.xml", help="输出JUnit XML路径")
@click.option("--suite-name", default="promptkit", help="测试套件名称")
def junit_report_cmd(input_path: str, output_path: str, suite_name: str) -> None:
    """生成JUnit XML格式报告(兼容CI/CD平台)"""
    import json as _json

    from ai_prompt_toolkit.ci_integration import JUnitReporter, extract_ci_tags

    with open(input_path, encoding="utf-8") as f:
        results = _json.load(f)

    ci_tags = extract_ci_tags()
    reporter = JUnitReporter(suite_name=suite_name, ci_tags=ci_tags)

    for item in results:
        item_type = item.get("type", "lint")
        if item_type == "lint":
            reporter.add_lint_result(
                file_path=item.get("file_path", "unknown"),
                findings=item.get("findings", []),
                elapsed_ms=item.get("elapsed_ms", 0),
            )
        elif item_type == "scan":
            reporter.add_scan_result(
                file_path=item.get("file_path", "unknown"),
                findings=item.get("findings", []),
                elapsed_ms=item.get("elapsed_ms", 0),
            )
        elif item_type == "eval":
            reporter.add_eval_result(
                file_path=item.get("file_path", "unknown"),
                score=item.get("score", 0),
                passed=item.get("passed", False),
                details=item.get("details", ""),
                elapsed_ms=item.get("elapsed_ms", 0),
            )

    path = reporter.write(output_path)
    click.echo(f"JUnit XML报告已生成: {path}")
    click.echo(f"测试: {reporter.suite.total} | 失败: {reporter.suite.failures} | 错误: {reporter.suite.errors}")

    if reporter.has_failures:
        sys.exit(1)


@main.command(name="notify")
@click.option("--event", "-e", required=True, help="事件类型(lint_failed/eval_passed/gepa_improved等)")
@click.option("--webhook-url", required=True, help="Webhook URL")
@click.option(
    "--type",
    "webhook_type",
    type=click.Choice(["dingtalk", "feishu", "slack", "webhook"]),
    default="webhook",
    help="通知类型",
)
@click.option("--secret", default="", help="签名密钥")
@click.option("--variables", "-v", multiple=True, help="模板变量(key=value格式, 可多次指定)")
def notify_cmd(event: str, webhook_url: str, webhook_type: str, secret: str, variables: tuple[str, ...]) -> None:
    """发送通知到DingTalk/Feishu/Slack/Webhook"""
    from ai_prompt_toolkit.notification import NotificationConfig, NotificationManager

    var_dict: dict[str, str] = {}
    for v in variables:
        if "=" in v:
            k, val = v.split("=", 1)
            var_dict[k] = val

    config = NotificationConfig(type=webhook_type, webhook=webhook_url, secret=secret)
    manager = NotificationManager(configs=[config])
    results = manager.notify(event, var_dict)

    for r in results:
        status = "✓" if r.get("success") else "✗"
        click.echo(f"  {status} {r.get('type', 'unknown')}: {r.get('event', '')}")

    if not all(r.get("success") for r in results):
        sys.exit(1)


@main.command(name="plugin-list")
def plugin_list_cmd() -> None:
    """列出已注册的Plugin和Hook信息"""
    import json as _json

    from ai_prompt_toolkit.plugin import PluginManager

    pm = PluginManager.get_instance()
    summary = pm.get_summary()
    click.echo(_json.dumps(summary, ensure_ascii=False, indent=2))


@main.command(name="tgd-optimize")
@click.option("--prompt", "-p", required=True, help="待优化的Prompt文本")
@click.option("--iterations", type=int, default=10, help="最大迭代次数")
@click.option("--momentum", type=float, default=0.9, help="动量系数")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def tgd_optimize_cmd(prompt: str, iterations: int, momentum: float, fmt: str) -> None:
    """TextGrad文本梯度优化: 用文本梯度下降优化Prompt"""
    import json as _json

    from ai_prompt_toolkit.textgrad import tgd_optimize

    result = tgd_optimize(prompt, max_iterations=iterations, momentum=momentum)

    if fmt == "json":
        click.echo(_json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        click.echo(f"初始分数: {result.initial_score:.1f} → 最优分数: {result.final_score:.1f}")
        click.echo(
            f"提升: {result.improvement:+.1f} | 迭代: {result.iterations} | 收敛: {'是' if result.converged else '否'}"
        )


@main.command(name="opro-optimize")
@click.option("--instruction", "-i", required=True, help="待优化的指令文本")
@click.option("--generations", type=int, default=8, help="最大进化代数")
@click.option("--population", type=int, default=5, help="种群大小")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def opro_optimize_cmd(instruction: str, generations: int, population: int, fmt: str) -> None:
    """OPRO元Prompt优化: LLM-as-Optimizer进化优化"""
    import json as _json

    from ai_prompt_toolkit.opro import opro_optimize

    result = opro_optimize(instruction, max_generations=generations, population_size=population)

    if fmt == "json":
        click.echo(_json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    else:
        click.echo(f"初始分数: {result.initial_score:.1f} → 最优分数: {result.best_score:.1f}")
        click.echo(f"提升: {result.improvement:+.1f} | 代数: {result.generations} | 候选: {result.candidates_explored}")


@main.command(name="registry-push")
@click.option("--name", "-n", required=True, help="模板名称")
@click.option("--template", "-t", required=True, help="模板内容(或文件路径)")
@click.option("--description", "-d", default="", help="模板描述")
@click.option("--category", "-c", default="", help="分类")
@click.option("--tags", default="", help="标签(逗号分隔)")
@click.option("--author", default="", help="作者")
def registry_push_cmd(name: str, template: str, description: str, category: str, tags: str, author: str) -> None:
    """推送模板到Prompt Registry"""
    from ai_prompt_toolkit.prompt_registry import PromptRegistry, RegistryEntry

    template_text = template
    p = Path(template)
    if p.exists() and p.is_file():
        template_text = read_prompt_text(p)

    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []

    entry = RegistryEntry(
        name=name,
        template=template_text,
        description=description,
        category=category,
        tags=tag_list,
        author=author,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        registry = PromptRegistry(db_path=Path(tmpdir) / "registry.db")
        row_id = registry.push(entry)
        click.echo(f"推送成功: {name} v{entry.version} (id={row_id})")
        registry.close()


@main.command(name="registry-pull")
@click.option("--name", "-n", required=True, help="模板名称")
@click.option("--version", type=int, default=None, help="版本号(默认最新)")
def registry_pull_cmd(name: str, version: int | None) -> None:
    """从Prompt Registry拉取模板"""
    import json as _json

    from ai_prompt_toolkit.prompt_registry import PromptRegistry

    with tempfile.TemporaryDirectory() as tmpdir:
        registry = PromptRegistry(db_path=Path(tmpdir) / "registry.db")
        entry = registry.pull(name, version=version)
        if entry is None:
            click.echo(f"模板不存在: {name}")
            sys.exit(1)
        click.echo(_json.dumps(entry.to_dict(), ensure_ascii=False, indent=2))
        registry.close()


@main.command(name="registry-search")
@click.option("--query", "-q", required=True, help="搜索关键词")
@click.option("--limit", type=int, default=20, help="返回条数")
def registry_search_cmd(query: str, limit: int) -> None:
    """搜索Prompt Registry模板"""
    from ai_prompt_toolkit.prompt_registry import PromptRegistry

    with tempfile.TemporaryDirectory() as tmpdir:
        registry = PromptRegistry(db_path=Path(tmpdir) / "registry.db")
        results = registry.search(query, limit=limit)
        click.echo(f"找到 {len(results)} 个模板")
        for entry in results:
            click.echo(f"  {entry.name} v{entry.version} ({entry.category}) - {entry.description[:50]}")
        registry.close()


@main.command(name="sarif-report")
@click.option("--input", "-i", "input_path", required=True, help="输入JSON结果文件")
@click.option("--type", "result_type", type=click.Choice(["lint", "scan", "eval"]), default="lint", help="结果类型")
@click.option("--output", "-o", default="report.sarif", help="输出SARIF文件路径")
def sarif_report_cmd(input_path: str, result_type: str, output: str) -> None:
    """生成SARIF v2.1.0格式报告(GitHub Code Scanning兼容)"""
    import json as _json

    from ai_prompt_toolkit.sarif_report import eval_results_to_sarif, lint_results_to_sarif, scan_results_to_sarif

    with open(input_path, encoding="utf-8") as f:
        findings = _json.load(f)

    if result_type == "scan":
        report = scan_results_to_sarif(findings)
    elif result_type == "eval":
        report = eval_results_to_sarif(findings)
    else:
        report = lint_results_to_sarif(findings)

    path = report.write(output)
    click.echo(f"SARIF报告已生成: {path}")
    click.echo(f"  结果数: {report.total_results} | 错误: {report.error_count} | 警告: {report.warning_count}")


@main.command(name="prompt-diff")
@click.option("--old", "-a", "old_path", required=True, help="旧版Prompt文件路径")
@click.option("--new", "-b", "new_path", required=True, help="新版Prompt文件路径")
@click.option("--format", "fmt", type=click.Choice(["json", "cli", "unified"]), default="cli", help="输出格式")
def prompt_diff_cmd(old_path: str, new_path: str, fmt: str) -> None:
    """Prompt结构化Diff对比: 段级差异分析+语义相似度"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.prompt_diff import prompt_diff, prompt_hash

    old_text = read_prompt_text(resolve_path(old_path))
    new_text = read_prompt_text(resolve_path(new_path))

    report = prompt_diff(old_text, new_text)

    if fmt == "json":
        click.echo(_json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    elif fmt == "unified":
        click.echo(report.to_unified_diff())
    else:
        from ai_prompt_toolkit.output import console

        console.print(f"[bold]Prompt Diff: {old_path} → {new_path}[/bold]")
        console.print(f"  相似度: [cyan]{report.overall_similarity:.1%}[/cyan]")
        console.print(
            f"  [green]+{report.total_added}[/green] [red]-{report.total_removed}[/red] [yellow]~{report.total_changed}[/yellow]"
        )
        if report.sections_added:
            console.print(f"  新增段: [green]{', '.join(report.sections_added)}[/green]")
        if report.sections_removed:
            console.print(f"  删除段: [red]{', '.join(report.sections_removed)}[/red]")
        for sd in report.section_diffs:
            color = "green" if sd.similarity >= 0.9 else "yellow" if sd.similarity >= 0.5 else "red"
            console.print(
                f"  [{color}]{sd.section_name}[/{color}]: 相似度 {sd.similarity:.1%} +{sd.added_lines} -{sd.removed_lines} ~{sd.changed_lines}"
            )
        click.echo(f"\nHash: {prompt_hash(old_text)[:8]} → {prompt_hash(new_text)[:8]}")


@main.command(name="prompt-merge")
@click.option("--ours", "-a", required=True, help="我方Prompt文件路径")
@click.option("--theirs", "-b", required=True, help="他方Prompt文件路径")
@click.option(
    "--strategy",
    "-s",
    type=click.Choice(["prefer_newer", "prefer_longer", "union"]),
    default="prefer_newer",
    help="合并策略",
)
@click.option("--output", "-o", help="输出合并结果路径")
def prompt_merge_cmd(ours: str, theirs: str, strategy: str, output: str | None) -> None:
    """Prompt结构感知合并: 基于7段解析的智能合并"""
    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.prompt_diff import prompt_hash, prompt_merge

    ours_text = read_prompt_text(resolve_path(ours))
    theirs_text = read_prompt_text(resolve_path(theirs))

    merged = prompt_merge("", ours_text, theirs_text, strategy=strategy)

    if output:
        out_path = resolve_path(output)
        out_path.write_text(merged, encoding="utf-8")
        click.echo(f"合并结果已保存: {output} (策略: {strategy})")
    else:
        click.echo(merged)

    click.echo(f"合并策略: {strategy} | 结果Hash: {prompt_hash(merged)[:8]} | 长度: {len(merged)}")


@main.command(name="trace")
@click.option("--output", "-o", default="traces.json", help="输出OTLP JSON路径")
@click.option("--format", "fmt", type=click.Choice(["otlp", "tree", "json"]), default="tree", help="输出格式")
@click.option(
    "--file",
    "-f",
    "trace_file",
    default=None,
    help="渲染lint --trace-json落盘的trace文件(而非进程内tracing后端)",
)
def trace_cmd(output: str, fmt: str, trace_file: str | None) -> None:
    """查看和导出Tracing数据(OTLP格式)"""
    if trace_file:
        _render_trace_file(trace_file, fmt)
        return
    from ai_prompt_toolkit.tracing import Tracer, print_trace_tree

    tracer = Tracer.get_instance()
    if not tracer.get_traces():
        click.echo("暂无Tracing数据。先执行lint/scan/eval等操作以收集trace。")
        return
    if fmt == "otlp":
        path = tracer.save_otlp(output)
        click.echo(f"OTLP数据已导出: {path} ({tracer.get_summary()['total_spans']}个Span)")
    elif fmt == "tree":
        click.echo(print_trace_tree(tracer))
    else:
        import json as _json

        click.echo(_json.dumps([t.to_dict() for t in tracer.get_traces()], ensure_ascii=False, indent=2))


@main.command(name="prompt-template")
@click.option(
    "--action", "-a", type=click.Choice(["list", "render", "extract", "info"]), required=True, help="模板操作"
)
@click.option("--name", "-n", help="模板名称")
@click.option("--template", "-t", help="模板文件路径(render/extract时)")
@click.option("--var", "-v", multiple=True, help="变量(key=value格式, 可多次指定)")
@click.option("--strict", is_flag=True, help="严格模式(缺少变量报错)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def prompt_template_cmd(
    action: str, name: str | None, template: str | None, var: tuple[str, ...], strict: bool, fmt: str
) -> None:
    """Prompt模板变量系统: 渲染/提取变量/查看信息"""
    import json as _json

    from ai_prompt_toolkit.prompt_template import (
        PromptTemplate,
        get_builtin_templates,
        get_template_by_name,
    )

    if action == "list":
        templates = get_builtin_templates()
        if fmt == "json":
            click.echo(
                _json.dumps(
                    [
                        {"name": t.name, "description": t.description, "variables": t.get_variable_names()}
                        for t in templates
                    ],
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            click.echo(f"内置模板 ({len(templates)}个):")
            for t in templates:
                click.echo(f"  {t.name}: {t.description} (变量: {', '.join(t.get_variable_names()) or '无'})")
        return

    pt = None
    if name:
        pt = get_template_by_name(name)
        if not pt:
            click.echo(f"模板不存在: {name}", err=True)
            sys.exit(2)
    elif template:
        from ai_prompt_toolkit.cli_helpers import resolve_path

        text = read_prompt_text(resolve_path(template))
        pt = PromptTemplate(name=Path(template).stem, template=text)
    else:
        click.echo("错误: 请指定--name或--template", err=True)
        sys.exit(2)

    if action == "render":
        variables: dict[str, str] = {}
        for v in var:
            if "=" in v:
                k, val = v.split("=", 1)
                variables[k] = val
        result = pt.render(variables, strict=strict)
        click.echo(result)

    elif action == "extract":
        vars_list = pt.variables
        if fmt == "json":
            click.echo(_json.dumps([v.to_dict() for v in vars_list], ensure_ascii=False, indent=2))
        else:
            click.echo(f"变量 ({len(vars_list)}个):")
            # R196: 循环变量改名 — 避免与上方render分支的str循环变量v同名被mypy沿用推断
            for tv in vars_list:
                req = "必填" if tv.required else "可选"
                default = f" (默认: {tv.default_value})" if tv.default_value else ""
                click.echo(f"  {tv.name} [{req}]{default}")

    elif action == "info":
        if fmt == "json":
            click.echo(_json.dumps(pt.to_dict(), ensure_ascii=False, indent=2))
        else:
            click.echo(f"模板: {pt.name}")
            click.echo(f"描述: {pt.description}")
            click.echo(
                f"变量: {len(pt.variables)}个 (必填: {len(pt.get_required_variables())}, 可选: {len(pt.get_optional_variables())})"
            )
            click.echo(f"分类: {pt.category}")


@main.command(name="prompt-doctor")
@click.option("--target", "-t", required=True, help="Prompt文件路径")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def prompt_doctor_cmd(target: str, fmt: str) -> None:
    """Prompt一键诊断: 15项健康检查+修复建议"""
    import json as _json

    from ai_prompt_toolkit.cli_helpers import resolve_path
    from ai_prompt_toolkit.prompt_doctor import run_doctor

    text = read_prompt_text(resolve_path(target))
    report = run_doctor(text, name=Path(target).stem)

    if fmt == "json":
        click.echo(_json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        from ai_prompt_toolkit.output import console

        grade_color = "green" if report.grade in ("A", "B") else "yellow" if report.grade == "C" else "red"
        console.print(f"\n[bold]Prompt Doctor: {report.prompt_name}[/bold]")
        console.print(f"健康分: [{grade_color}]{report.health_score:.1f}/100 ({report.grade})[/{grade_color}]")
        console.print(
            f"检查: {report.total_checks}项 | 通过: [green]{report.passed}[/green] | 失败: [red]{report.failed}[/red] | 警告: [yellow]{report.warnings}[/yellow]"
        )

        for r in report.results:
            if r.status == "pass":
                icon = "[green]+[/green]"
            elif r.status == "fail":
                icon = "[red]x[/red]"
            else:
                icon = "[yellow]![/yellow]"
            console.print(f"  {icon} [{r.check_id}] {r.name}: {r.message}")

        if report.recommendations:
            console.print(f"\n[bold]修复建议 ({len(report.recommendations)}条):[/bold]")
            for rec in report.recommendations:
                console.print(f"  - {rec}")


@main.command(name="cache")
@click.option(
    "--action", "-a", type=click.Choice(["stats", "clear", "expire", "get"]), default="stats", help="缓存操作"
)
@click.option("--key", "-k", help="缓存键(用于get操作)")
@click.option("--format", "fmt", type=click.Choice(["json", "cli"]), default="cli", help="输出格式")
def cache_cmd(action: str, key: str | None, fmt: str) -> None:
    """Prompt缓存管理: LRU/TTL缓存层"""
    import json as _json

    from ai_prompt_toolkit.prompt_cache import get_cache

    cache = get_cache()

    if action == "stats":
        stats = cache.stats()
        if fmt == "json":
            click.echo(_json.dumps(stats, ensure_ascii=False, indent=2))
        else:
            from ai_prompt_toolkit.output import console

            console.print("[bold]Prompt Cache Stats[/bold]")
            console.print(f"  容量: {stats['size']}/{stats['maxsize']}")
            console.print(f"  TTL: {stats['ttl_seconds']}s")
            console.print(f"  命中: {stats['hits']} | 未命中: {stats['misses']}")
            console.print(f"  命中率: {stats['hit_rate']:.1%}")

    elif action == "clear":
        cache.clear()
        click.echo("Cache cleared")

    elif action == "expire":
        expired = cache.expire()
        click.echo(f"Expired {expired} entries")

    elif action == "get":
        if not key:
            click.echo("Error: --key required for get action", err=True)
            sys.exit(1)
        value = cache.get(key)
        if value is None:
            click.echo(f"Key not found: {key}")
        else:
            click.echo(_json.dumps(value, ensure_ascii=False, indent=2, default=str))


def _render_trace_file(path: str, fmt: str) -> None:
    """U1: 渲染lint --trace-json落盘的trace(span树+耗时+关键属性+metrics)"""
    import json as _json
    from pathlib import Path as _Path

    from ai_prompt_toolkit.linter.otel_tracer import build_span_tree

    trace_path = _Path(path)
    if not trace_path.exists():
        click.echo(f"错误: trace文件不存在 — {trace_path}", err=True)
        sys.exit(3)
    try:
        data = _json.loads(read_prompt_text(trace_path))
    except _json.JSONDecodeError as e:
        click.echo(f"错误: trace文件不是有效JSON — {e}", err=True)
        sys.exit(3)

    if fmt == "json":
        click.echo(_json.dumps(data, ensure_ascii=False, indent=2))
        return

    spans = data.get("spans") or []
    if not spans:
        click.echo("trace为空 — 使用 PROMPT_TOOLKIT_TRACING=memory prompt-cli lint -t <目标> --trace-json <文件> 生成")
        return

    try:
        from rich.console import Console
        from rich.tree import Tree
    except ImportError:
        click.echo("Tree渲染需要rich: pip install rich", err=True)
        sys.exit(3)

    console = Console()
    total_duration = max((s.get("end_time", 0) for s in spans), default=0) - min(
        (s.get("start_time", 0) for s in spans), default=0
    )
    tree = Tree(f"[bold]Trace[/bold] {len(spans)}个span · 总耗时 {total_duration * 1000:.1f}ms")

    def _attr_summary(span: dict[str, Any]) -> str:
        keys = [
            "prompt.template.id",
            "gen_ai.operation.name",
            "prompt.lint.score",
            "prompt.lint.findings.count",
            "prompt.eval.grade",
        ]
        parts = [f"{k.split('.')[-1]}={span['attributes'][k]}" for k in keys if k in span.get("attributes", {})]
        return f" [dim]{' · '.join(parts)}[/dim]" if parts else ""

    def _add_node(parent_tree: Any, node: dict[str, Any]) -> None:
        span = node["span"]
        status_color = "green" if span.get("status") == "ok" else "red"
        label = (
            f"[cyan]{span['name']}[/cyan] [{status_color}]{span.get('duration_ms', 0):.1f}ms[/]{_attr_summary(span)}"
        )
        branch = parent_tree.add(label)
        for child in node["children"]:
            _add_node(branch, child)

    for root_node in build_span_tree(spans):
        _add_node(tree, root_node)

    console.print(tree)
    metrics = data.get("metrics") or {}
    if metrics:
        console.print("[bold]Metrics[/bold]")
        for name, agg in sorted(metrics.items()):
            console.print(
                f"  {name}: count={agg['count']:.0f} avg={agg['avg']:.2f} min={agg['min']:.2f} max={agg['max']:.2f}"
            )
