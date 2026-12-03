"""CLI命令 — 新用户 3 步引导（`quickstart`）。

R396 背景（实测, 非推测）：`ai_prompt_toolkit.onboarding.run_onboarding` 是一个完整的
3 步向导（建项目结构 → 编译第一个模板 → Lint + 安全扫描, 带逐步骤反馈与失败定位）,
但**全仓没有任何 CLI 入口** —— `grep -rn run_onboarding src/` 只有定义本身, 唯一调用者
是 `tests/test_onboarding.py`。也就是说: 一个"最好的引导是用户感觉不到引导"的能力,
对新用户完全不可达（想用只能 import 它写 Python）。

这个模块只做"接线"：参数解析 + 输出通道 + 退出码。向导逻辑本身零改动
（`run_onboarding` 仍是唯一真源, 不复制任何步骤代码）。

stdio 契约沿用 R393：
  - `--json` → stdout 只有 JSON 报告（向导逐步骤 print 自动抑制, 否则会污染机器面）;
  - 人读面（默认）→ 向导自带的逐步反馈 + 结尾三行摘要;
  - 有失败步骤 → 退出码 2（成功=0; lint/scan 发现数不算失败 —— 空模板必然有 finding）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

from ai_prompt_toolkit.cli_core import main


@main.command("quickstart")
@click.option("--target", "-t", default=".", help="项目目录(默认当前目录)")
@click.option("--non-interactive", is_flag=True, help="非交互模式: 只输出最终摘要(不打分步骤框)")
@click.option("--json", "as_json", is_flag=True, help="JSON输出(供CI/脚本消费; 自动抑制分步输出)")
def quickstart(target: str, non_interactive: bool, as_json: bool) -> None:
    """3步上手引导: 建项目结构 → 编译第一个模板 → Lint+安全扫描"""
    from ai_prompt_toolkit import __version__
    from ai_prompt_toolkit.onboarding import run_onboarding

    quiet = non_interactive or as_json
    # R396: 目标不可写/是文件时 `run_onboarding` 的 base.mkdir 会抛 OSError ——
    # 此前只在测试里调用, 没人见过 CLI 上的 traceback。这里收敛为一行错误 + exit 2。
    try:
        result = run_onboarding(target, non_interactive=quiet)
    except OSError as e:
        click.echo(f"错误: 无法在 {target} 初始化项目 — {e}", err=True)
        sys.exit(2)

    payload = {
        "_report_type": "quickstart",
        "version": __version__,
        "target": str(Path(target).resolve()),
        **result,
    }

    if as_json:
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        click.echo(
            f"\n引导摘要 | 步骤 {result['steps_completed']}/3 | 新文件 {result['files_created']} | "
            f"Lint 问题 {result.get('lint_findings', 0)} | 扫描发现 {result.get('scan_findings', 0)}"
        )
        if result["errors"]:
            for err in result["errors"]:
                click.echo(f"  ✗ {err}", err=True)
        else:
            click.echo("  ✓ 三步全部完成 — 继续: prompt-cli lint -t templates/")

    if result["errors"]:
        sys.exit(2)
