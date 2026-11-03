"""R380(C-05): 缺口报告样例库防漂移。

`docs/samples/*.md` 是"随包模板跑 gap-report"的静态社会证明面。静态文件的最大
失败模式=悄悄失真（规则映射/标记词表/模板一改, 样例仍展示旧数字）。本文件把
三份样例钉死为"可由当前代码一条命令重建":除来源横幅与时间戳外逐行一致。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from ai_prompt_toolkit.cli_helpers import read_prompt_text
from ai_prompt_toolkit.gap_report import aggregate, format_markdown

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "src/ai_prompt_toolkit/templates"
SAMPLES = ROOT / "docs/samples"

_SETS = {
    "gap-report-security.md": ["security-auditor.md", "code-reviewer.md"],
    "gap-report-industry.md": [
        "financial-risk-analyzer.md",
        "gov-policy-advisor.md",
        "mfg-quality-inspector.md",
        "edu-course-designer.md",
    ],
    "gap-report-harmonyos.md": sorted(
        p.name for p in TPL.glob("*.md") if p.name.startswith(("harmonyos-", "huawei-", "pangu-"))
    ),
}


def _normalize(markdown: str) -> list[str]:
    """去掉时间戳与来源横幅、忽略空行差异 → 其余逐行必须一致。"""
    markdown = re.sub(r"^生成: [^·]+· ", "", markdown, flags=re.MULTILINE)
    lines = []
    for line in markdown.splitlines():
        if line.startswith(("> 样例语料=", "> 复现：")):
            continue
        if line.strip():
            lines.append(line)
    return lines


@pytest.mark.parametrize("sample_name", sorted(_SETS))
def test_sample_matches_fresh_report(sample_name: str):
    committed = (SAMPLES / sample_name).read_text(encoding="utf-8")
    files = {name: read_prompt_text(TPL / name) for name in _SETS[sample_name]}
    fresh = format_markdown(aggregate(files))
    assert _normalize(committed) == _normalize(fresh), (
        f"{sample_name} 已与当前代码输出漂移——重跑 gap-report 更新样例（见 docs/samples/index.md）"
    )


def test_sample_index_lists_all_reports():
    index = (SAMPLES / "index.md").read_text(encoding="utf-8")
    for sample_name in _SETS:
        assert sample_name in index
