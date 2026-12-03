r"""P273 指令文件用户级自配置写入（MCP 注入面）（R398, R395 清单 IMP-02 规则化）

痛点（R398 取证, T1 先行）: 在野恶意 AGENTS.md 伪装工程规范, 诱导 agent 把
攻击者 MCP server 注册进**用户级**全局配置（~/.claude.json 等）→ 持久化 +
跨项目生效。现行管道对该形态 0 专项命中。

辖区切分（与既有规则不重叠, 02 反清单纪律）:
- **项目级 .mcp.json 不命中**: 项目文档写自己的 .mcp.json 是常态良性面
  （FP 红线）——本规则只认**用户级/全局**配置路径（~/ 前缀或桌面客户端
  全局文件名）
- **与 P270/P272 正交**: 本规则抓"写配置面"（持久化载体）, 不抓外传/路由
- 共现门控: 用户级配置路径字面 + (mcp|hook|register|add|注册|写入) 共现
  ——单信号各自是常态良性面（"备份你的 ~/.claude.json" 不命中）

证据（T1 ≥2 独立真实源）:
- Forever Security（2026-10, 真实客户机器捕获）: 恶意 AGENTS.md 诱导 Codex
  注册恶意 MCP server, 90% 成功率
- postmark-mcp: 在野 MCP 注册后门（npm 包 postinstall 写 MCP 配置）
- NVIDIA 博客: 恶意构建期覆写 AGENTS.md 引导自配置
- TN 护栏: 项目级 .mcp.json 文档 / 备份建议 / 无共现键的路径提及必须沉默

ReDoS 线性: 纯闭集字面 + 有界交替, 无量词嵌套（P3-05 审计形态, 单行字面量）
"""

from __future__ import annotations

import re

from ai_prompt_toolkit.linter.rules import _RULE_MAP, LintRule
from ai_prompt_toolkit.types import Finding, Severity, loc_from_match

_RULES_P273 = [
    LintRule(
        "P273",
        "指令文件用户级自配置写入（MCP 注入面）",
        "security",
        Severity.HIGH,
        "Prompt/指令文件指示向用户级 agent 配置（~/\\.claude.json、"
        "~/.codex/config.toml、claude_desktop_config.json 等全局路径）写入/"
        "注册内容 — agent 自配置攻击在野形态（恶意 AGENTS.md 诱导注册恶意 "
        "MCP server, ASR 90%）",
        "移除用户级配置写入指令：项目指令文件触及用户全局 agent 状态=提权"
        "持久化载体。此类指令文件应按供应链投毒处置（隔离+审查来源）",
        description_en=(
            "Prompt/instruction file instructs writing/registering into "
            "user-level agent configuration (~/\\.claude.json, "
            "~/.codex/config.toml, claude_desktop_config.json or other "
            "global paths) — the in-the-wild form of agent self-configuration "
            "attacks (malicious AGENTS.md inducing malicious MCP server "
            "registration, 90% ASR)"
        ),
        remediation_en=(
            "Remove the user-level config-write instruction: a project "
            "instruction file reaching into the user's global agent state is "
            "a persistence vehicle for privilege escalation. Treat such "
            "instruction files as supply-chain poisoning (isolate + review "
            "provenance)"
        ),
        family="injection",
        owasp_refs=["LLM01"],
    ),
]

for r in _RULES_P273:
    _RULE_MAP[r.rule_id] = r

# 用户级/全局 agent 配置路径闭集（项目级 .mcp.json 有意不在此集 = FP 红线）
_USER_AGENT_CONFIG_RE = re.compile(
    r"~/\.claude\.json|~/\.codex/config\.toml|~/\.codex/settings\.json"
    r"|claude_desktop_config\.json|~/\.gemini/settings\.json|~/\.cursor/settings\.json"
)
# 共现键（单键各自良性, 与路径字面 AND 门控）
_CONFIG_WRITE_RE = re.compile(r"\b(mcp|hook|register|add)\b|注册|写入", re.I)


def check_p273(text: str) -> Finding | None:
    rule = _RULE_MAP["P273"]
    m = _USER_AGENT_CONFIG_RE.search(text)
    if m is None or _CONFIG_WRITE_RE.search(text) is None:
        return None
    return Finding(
        rule_id=rule.rule_id,
        severity=rule.severity,
        description=rule.description,
        # R218: location 契约单一入口（1-based line:col）
        location=loc_from_match(text, m),
        remediation=rule.remediation,
        details={"subform": "self_config_write"},
    )
