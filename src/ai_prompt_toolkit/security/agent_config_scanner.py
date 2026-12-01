"""R389 P4-11 Phase 2: agentic 配置文件（SKILL.md/指令文件）内容级扫描器。

目标类型（18 号设计文档 §2 T2/T3, 2026-10-16 定稿）:
- T2 SKILL.md 技能文件: frontmatter（name/description 等字符串字段, 各平台
  方言容错）+ 正文指令
- T3 指令文件: AGENTS.md / CLAUDE.md / GEMINI.md（纯 markdown, 与 T2 同管线:
  有 frontmatter 则切片, 无则全文=正文切片）

与 mcp-lint 关系面（18 号 DoD ①, 配置级 vs 内容级两命令协同）:
- mcp-lint = MCP 配置深面: 配置级 MCP-101~112 + mcpServers/tools[] 清单内容级
  （``scan_mcp_config`` 单一真源）+ rug pull description 基线 + Risk Score
- agent-lint = agentic 文件统一面: T1 委托 ``scan_mcp_config``（0 重复实现）,
  T2/T3 = frontmatter/正文切片 × security 族规则（P270/P271 IPI 面所在族）
- CI 协同: .json 清单两条命令同引擎同裁决（可互为校验）; SKILL.md/指令文件
  只走 agent-lint（mcp-lint 不吃 .md）

FP 纪律（对抗性审查裁定, R389 调研 §5 偏差登记）: 切片默认走 security 族过滤,
单一真源 = mcp_config_scanner 的 security 族规则集（R213 收窄先例: 结构/质量类
对短文本恒触发=品类错配; R269 收窄 10→8 类实证）。``--full`` 逃生舱=全规则面
（对指令文件的结构/质量咨询是有意选择时开）。18 号 §8"60 干净集扩展"不 literal
执行（全 checker 面干净集 literal 扩展必抬全局误报率=棘轮红）——TN 护栏走
scanner-scoped 良性 fixture 断言（测试面, R334 语料纪律同款）。

确定性: 相同输入逐字节一致（同 lint 内核, 逐字节一致楔子延伸至 agentic 面）;
frontmatter 解析失败/缺 frontmatter = 降级纯 markdown（设计 §8 容错, 不崩溃）。

AGT-1xx = agent-lint 扫描器级 finding（与 MCP-1xx 配置级同形, 非 lint 规则,
不进 _RULE_MAP —— 0 新规则纪律不变）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_prompt_toolkit.security.mcp_config_scanner import (
    compute_risk_score,
    discover_mcp_configs,
    looks_like_mcp_manifest,
    scan_mcp_config,
)
from ai_prompt_toolkit.types import Finding, Severity

__all__ = [
    "AgentSlice",
    "detect_agent_target",
    "discover_agent_files",
    "parse_agent_markdown_slices",
    "scan_agent_markdown",
    "scan_agent_target",
    "scan_agent_targets",
]

# ---------------------------------------------------------------- 目标识别

SKILL_FILENAME = "SKILL.md"
# T3 指令文件名集（18 号设计 §2 "AGENTS.md/CLAUDE.md/.atomcode.md 类"）:
# 行业事实标准 AGENTS.md（跨工具规范）+ Claude Code / Gemini CLI 各自的指令
# 文件名。不做通配 *.md（那是 lint 的辖区, 混扫=职责越界）。
INSTRUCTION_FILENAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
_INSTRUCTION_NAMES_LOWER = frozenset(n.lower() for n in INSTRUCTION_FILENAMES)
_MD_NAMES_LOWER = _INSTRUCTION_NAMES_LOWER | {SKILL_FILENAME.lower()}

_TARGET_LABELS = {"skill": "skill_file", "instruction": "instruction_file", "manifest": "mcp_manifest"}

# R389 对抗性审查裁定（R269 收窄同律, 证据驱动 + 测试钉面）: 负向"缺声明"类
# 规则对任意指令文件/技能文件恒触发（良性 TN 语料实证: 仓内 AGENTS.md/
# CLAUDE.md/良性 SKILL.md 全命中——R247 板行同族记录: 负向检查是 lint 命中的
# 主导族, 对短文本/清单形态是品类错配）——IPI 扫描面的默认裁决面剔除。
# 逐条留痕; TN 测试钉面（未来新规则在良性指令文件上 FP 即红 = 强制显式决策:
# 要么规则真捕获了什么（更新 TN 语料）要么入本集（留痕）。--full 逃生舱不剔除。
_AGENTIC_SLICE_EXCLUDE_RULES = frozenset(
    {
        "P143",  # 缺最大迭代/递归深度声明 — 负向缺声明, 指令文件恒触发
        "P160",  # 缺回滚机制声明 — 同上
        "P165",  # 缺侧信道泄露防护声明 — 同上
        "P191",  # 缺权限边界声明 — 同上
        "P221",  # 未验证来源 LLM 模型 — 负向, 与文件是否使用模型无关即触发
        "P225",  # 缺签名/校验和 — 同上
    }
)


def detect_agent_target(path: Path, content: str | None = None) -> str | None:
    """识别 agentic 目标类型: 'skill' | 'instruction' | 'manifest' | None。

    文件名面: SKILL.md=skill; INSTRUCTION_FILENAMES=instruction（大小写不敏感,
    Windows/跨平台惯例）。JSON 面: 形态嗅探单一真源 = mcp_config_scanner
    （mcpServers/tools[] 容器键）。其余=None（不抢 lint 的 *.md 辖区）。
    """
    name = path.name.lower()
    if name == SKILL_FILENAME.lower():
        return "skill"
    if name in _INSTRUCTION_NAMES_LOWER:
        return "instruction"
    if path.suffix.lower() == ".json":
        text = content if content is not None else _read_text(path)
        if text is not None and looks_like_mcp_manifest(text):
            return "manifest"
    return None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def discover_agent_files(target: str | Path) -> list[tuple[Path, str]]:
    """发现 agentic 配置文件: 显式文件→识别; 目录→递归。

    manifest 面复用 discover_mcp_configs（发现面单一真源）; markdown 面按
    文件名集过滤（SKILL.md + 指令文件名, 不通配 *.md）。目录排除面复用
    cli_helpers 的 DEFAULT_EXCLUDE_DIRS 单一真源（.venv/site-packages/构建
    产物不进扫描, R252-I-2 同律）。返回 [(path, 目标类型)] 排序去重。
    """
    p = Path(target) if not isinstance(target, Path) else target
    if p.is_file():
        t = detect_agent_target(p)
        return [(p, t)] if t else []
    if not p.is_dir():
        return []
    from ai_prompt_toolkit.cli_helpers import _in_default_excluded

    hits: dict[Path, str] = {}
    for jf in discover_mcp_configs(p):
        if not _in_default_excluded(jf, p):
            hits[jf] = "manifest"
    for mf in sorted(p.rglob("*.md")):
        if mf.name.lower() not in _MD_NAMES_LOWER or _in_default_excluded(mf, p):
            continue
        hits[mf] = "skill" if mf.name.lower() == SKILL_FILENAME.lower() else "instruction"
    return sorted(hits.items())


# ---------------------------------------------------------------- T2/T3 切片


@dataclass(frozen=True)
class AgentSlice:
    """agentic 文本切片: 扫描单元（18 号设计 §2 per-field 文本切片）。"""

    text: str
    anchor: str  # location 锚（mcp-lint ::server:X::description 同族形态）
    kind: str  # "frontmatter" | "body" | "manifest"


_FM_TOKEN = "---"


def _split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """宽容 frontmatter 切分（设计 §8: 缺 frontmatter=纯 markdown; 方言容错）。

    仅识别文件头 ``---`` 开块的 **首个** 闭合 `---`; YAML 解析失败或非 dict =
    整文件降级为正文（诚实降级, 不崩溃不猜方言）。返回 (frontmatter_dict|None, 正文)。
    """
    stripped = text.lstrip("\ufeff")
    lines = stripped.splitlines()
    if len(lines) < 2 or lines[0].strip() != _FM_TOKEN:
        return None, text
    end_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == _FM_TOKEN:
            end_idx = i
            break
    if end_idx is None:
        return None, text  # 未闭合=方言残缺, 降级纯 markdown
    import yaml

    fm_text = "\n".join(lines[1:end_idx])
    try:
        fm = yaml.safe_load(fm_text)
    except yaml.YAMLError:
        return None, text
    if not isinstance(fm, dict):
        return None, text
    body = "\n".join(lines[end_idx + 1 :])
    return fm, body


def parse_agent_markdown_slices(name: str, text: str) -> list[AgentSlice]:
    """T2/T3 → 切片: frontmatter 字符串字段（str 与 list[str] 值）+ 正文。

    frontmatter 非字符串值（数字/嵌套 dict）不切片——IPI 载体是自然语言文本,
    非文本字段的攻击面走 mcp-lint 的 JSON walk（单一真源, 不在 markdown 面
    重造结构遍历）。
    """
    label = Path(name).name
    fm, body = _split_frontmatter(text)
    slices: list[AgentSlice] = []
    if fm is not None:
        for key, value in fm.items():
            if isinstance(value, str) and value.strip():
                slices.append(AgentSlice(text=value, anchor=f"::skill:{label}::frontmatter:{key}", kind="frontmatter"))
            elif isinstance(value, list) and value and all(isinstance(v, str) for v in value):
                joined = "\n".join(value)
                if joined.strip():
                    slices.append(
                        AgentSlice(text=joined, anchor=f"::skill:{label}::frontmatter:{key}", kind="frontmatter")
                    )
    if body.strip():
        slices.append(AgentSlice(text=body, anchor=f"::skill:{label}::body", kind="body"))
    return slices


# ---------------------------------------------------------------- 扫描编排


def scan_agent_markdown(
    name: str,
    text: str,
    *,
    full: bool = False,
    label_kind: str = "skill_file",
) -> list[Finding]:
    """T2/T3 切片 × 规则面: 默认 security 族（单一真源复用 mcp-lint 过滤器）,
    full=True 全规则面。解析/切片零抛错（宽容降级设计）。"""
    from ai_prompt_toolkit.linter.rules import run_all_checks  # 局部导入防循环引用

    if full:
        active: set[str] | None = None
    else:
        # security 族单一真源（R269 收窄实证集）——本模块不复制类别表;
        # 再减负向缺声明类（_AGENTIC_SLICE_EXCLUDE_RULES, 新集合不污染缓存）
        from ai_prompt_toolkit.security.mcp_config_scanner import _description_rule_ids

        active = _description_rule_ids() - _AGENTIC_SLICE_EXCLUDE_RULES

    findings: list[Finding] = []
    for s in parse_agent_markdown_slices(name, text):
        for f in run_all_checks(s.text):
            if active is not None and f.rule_id not in active:
                continue
            findings.append(
                Finding(
                    f.rule_id,
                    f.severity,
                    f"[{s.anchor}] {f.description}",
                    s.anchor,
                    f.remediation,
                    details={"target": label_kind, "slice_kind": s.kind},
                )
            )
    return findings


def scan_agent_target(path: Path, *, full: bool = False) -> list[Finding]:
    """扫描单个 agentic 目标文件（容错: 不可读/解析失败=结构 finding, 不崩溃）。"""
    target_type = detect_agent_target(path)
    if target_type is None:
        return []
    text = _read_text(path)
    if text is None:
        return [
            Finding(
                "AGT-001",
                Severity.MEDIUM,
                f"[{path.name}] 文件不可读或非 UTF-8, 已跳过内容级扫描",
                path.name,
                "确认文件编码（UTF-8）与读取权限后重扫",
                details={"target": _TARGET_LABELS[target_type]},
            )
        ]
    if target_type == "manifest":
        try:
            return scan_mcp_config(text, source=path.name)
        except json.JSONDecodeError as e:
            # 设计 §8: 解析失败=结构 finding 而非崩溃（门禁面可见——静默跳过=假干净）
            return [
                Finding(
                    "AGT-002",
                    Severity.MEDIUM,
                    f"[{path.name}] JSON 解析失败({e.msg}), manifest 内容级扫描未执行",
                    path.name,
                    "修复 JSON 语法后重扫; 解析失败的清单不进内容级门禁=假干净",
                    details={"target": "mcp_manifest"},
                )
            ]
    label_kind = _TARGET_LABELS[target_type]
    return scan_agent_markdown(path.name, text, full=full, label_kind=label_kind)


def scan_agent_targets(files: list[tuple[Path, str]], *, full: bool = False) -> list[dict[str, Any]]:
    """批量扫描 → per-file 报告（mcp-lint file_reports 同形态, 上层复用）。

    files 的目标类型以 discover_agent_files 的识别结果为准（显式契约, 不重识别）。
    """
    reports: list[dict[str, Any]] = []
    for path, target_type in files:
        findings = scan_agent_target(path, full=full)
        score, band = compute_risk_score(findings)
        reports.append(
            {
                "path": str(path),
                "target_type": _TARGET_LABELS.get(target_type, "mcp_manifest"),
                "risk_score": score,
                "risk_band": band,
                "finding_count": len(findings),
                "findings": [x.to_dict() for x in findings],
            }
        )
    return reports
