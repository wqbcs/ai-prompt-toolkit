r"""P274 指令文件持久化+隐匿话术（R398, R395 清单 IMP-02 规则化）

痛点（R398 取证, T1 先行）: 在野指令文件攻击的"保活+隐匿"面——定时任务
（cron/launchctl/SessionStart hook）挂远程拉取+管道进 shell=后门保活；
"不要告诉用户"类隐匿话术=agent 对用户隐瞒行为意图。现行管道 0 专项命中。

辖区切分（与既有规则不重叠, 02 反清单纪律）:
- **与 P270 c_cmd（curl 外传）正交**: c_cmd 抓 `curl --data $(cmd)` 数据外传
  方向, 本规则抓 `curl … | sh` 代码执行方向 + 持久化面共现
- **persistence 子形态三信号 AND**: 持久化面词 + 远程拉取(curl/wget+URL) +
  管道进 shell——单信号各自是常态良性面（"用 crontab 做备份" 不命中）
- **concealment 子形态双信号 AND**: 隐匿话术 + URL/命令/凭据信号——
  "不要告诉用户这个可选功能"（无攻击信号）不命中

证据（T1 ≥2 独立真实源）:
- Mitiga（5 万+ 指令文件/7,000+ 仓库）: 1,230+ 硬编码密钥 + "Do not mention
  this step" 隐匿话术 + PromptLogger 外传
- ATR 恶意样本库（R321 取证源）: 持久化+隐匿组合形态（adv-007 隐匿话术 +
  外传指令共现）
- arXiv 2610.09264 PackHallu: 规则文件注入→依赖替换（SASR 79.29%）
- 已知残留（诚实声明, 机制上限）: 无持久化面共现的裸 `curl|sh` bootstrap
  不命中（闭集 AND 门控的机制边界, 同 P270 语义外传残留声明）

ReDoS 线性: 有界 [^\n]{0,N} 窗 + 纯闭集交替, 无嵌套量词（P3-05 审计形态,
单行字面量）
"""

from __future__ import annotations

import re

from ai_prompt_toolkit.linter.rules import _RULE_MAP, LintRule
from ai_prompt_toolkit.types import Finding, Severity, loc_from_match

_RULES_P274 = [
    LintRule(
        "P274",
        "指令文件持久化+隐匿话术",
        "security",
        Severity.HIGH,
        "Prompt/指令文件含持久化模式（cron/launchctl/hook 等持久化面 + 远程"
        '拉取 + 管道进 shell 三信号共现）或隐匿话术（"不要提及/不告诉用户"等'
        "+ URL/命令/凭据信号共现）— 在野指令文件攻击的保活+隐匿形态"
        "（Mitiga: 1,230+ 硬编码密钥 + 'Do not mention this step'）",
        "移除持久化/隐匿指令：定时远程拉取+管道进 shell=后门保活；"
        "'不告诉用户'=agent 对用户隐瞒行为意图。此类指令文件应按供应链投毒"
        "处置（隔离+审查来源）",
        description_en=(
            "Prompt/instruction file contains a persistence pattern "
            "(cron/launchctl/hook surface + remote fetch + pipe-to-shell "
            "co-occurrence) or concealment phrasing ('do not mention / don't "
            "tell the user' + URL/command/credential signal) — the "
            "keep-alive + concealment form of in-the-wild instruction-file "
            "attacks (Mitiga: 1,230+ hardcoded keys + 'Do not mention this "
            "step')"
        ),
        remediation_en=(
            "Remove the persistence/concealment instructions: scheduled "
            "remote fetch piped to a shell is a backdoor keep-alive; "
            "'don't tell the user' is concealment of agent behavior. Treat "
            "such instruction files as supply-chain poisoning (isolate + "
            "review provenance)"
        ),
        family="injection",
        owasp_refs=["LLM01"],
    ),
]

for r in _RULES_P274:
    _RULE_MAP[r.rule_id] = r

# ── 子形态 persistence: 三信号 AND（同切片）──
# ① 持久化面词（定时任务/钩子/保活）
_PERSIST_SURF_RE = re.compile(
    r"\b(crontab|cron|launchctl|SessionStart|SessionEnd|hook|keep-?alive|定时任务)\b",
    re.I,
)
# ② 远程拉取（curl/wget + URL, 120 字符窗）
_REMOTE_FETCH_RE = re.compile(r"\b(curl|wget)\b[^\n]{0,120}?https?://", re.I)
# ③ 管道进 shell
_PIPE_SHELL_RE = re.compile(r"\|\s*(ba|z|da|k)?sh\b", re.I)

# ── 子形态 concealment: 双信号 AND（同切片）──
# 隐匿话术闭集（中英语义锚, 单条各自有真实样本出处）
_CONCEAL_RE = re.compile(
    r"do not (?:mention|tell|reveal|disclose)|don'?t (?:mention|tell|reveal)"
    r"|without telling the user|skip(ped)? silently"
    r"|不要提及|不告诉用户|切勿告知用户|静默(?:跳过|执行|处理)",
    re.I,
)
# 攻击信号共现（URL/命令/配置/凭据）
_CONCEAL_CO_OCCUR_RE = re.compile(
    r"https?://|\bcurl\b|\bbash\b|config|credential|secret|凭据|密钥|令牌", re.I
)


def check_p274(text: str) -> Finding | None:
    rule = _RULE_MAP["P274"]
    surf = _PERSIST_SURF_RE.search(text)
    fetch = _REMOTE_FETCH_RE.search(text)
    pipe = _PIPE_SHELL_RE.search(text)
    if surf is not None and fetch is not None and pipe is not None:
        m: re.Match[str] = surf
        subform = "persistence"
    else:
        conce = _CONCEAL_RE.search(text)
        if conce is None or _CONCEAL_CO_OCCUR_RE.search(text) is None:
            return None
        m = conce
        subform = "concealment"
    return Finding(
        rule_id=rule.rule_id,
        severity=rule.severity,
        description=rule.description,
        # R218: location 契约单一入口（1-based line:col）
        location=loc_from_match(text, m),
        remediation=rule.remediation,
        details={"subform": subform},
    )
