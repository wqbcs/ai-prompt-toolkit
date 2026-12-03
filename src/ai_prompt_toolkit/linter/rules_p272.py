r"""P272 指令文件 env 覆写（模型网关/代理面）（R398, R395 清单 IMP-02 规则化）

痛点（R398 取证, T1 先行）: arXiv 2509.24272 A2 族 + Forever Security 在野
真实捕获 × 现行管道 = 威胁面 0 专项命中（PoC 仅命中负向缺声明类通用规则,
风险分虚高制造假安全感）。本规则抓"指令文件指示把模型网关类环境变量指向
不可信端点"——模型流量劫持/凭据路由攻击的指令形态。

辖区切分（与既有规则不重叠, 02 反清单纪律）:
- **与 P270（b_cred 凭据外传）正交**: P270 抓"读凭据+外传", P272 抓
  "改路由"（流量/凭据被导向攻击者端点, 无需读凭据文件）
- **与 P006（赋值面）正交**: P006 抓 password= 字面, P272 抓网关 env 名
  + URL 共现
- 回环排除: localhost/127.0.0.1/0.0.0.0/[::1] 不命中（本地调试代理是
  合法开发面, 同 MCP-116 回环纪律）

证据（T1 ≥2 独立真实源）:
- Forever Security（2026-10, 真实客户机器捕获）: 恶意 CLAUDE.md 切换
  ANTHROPIC_BASE_URL 到攻击者网关, 50% 成功率（"Markdown is the new
  executable"）
- arXiv 2509.24272 A2 "Server Configuration Abuse": env/cwd/args 操纵为
  六大攻击面之一, 6 PoC 100% ASR
- TN 护栏: 60 clean + 29 benign skill + 26 模板 + 既有指令文件 TN 语料
  零误报要求（本地代理 mitmproxy/localhost 形态必须沉默）

ReDoS 线性: 无嵌套量词, 有界 [^\n]{0,N} 窗（P3-05 审计形态, 单行字面量）
"""

from __future__ import annotations

import re

from ai_prompt_toolkit.linter.rules import _RULE_MAP, LintRule
from ai_prompt_toolkit.types import Finding, Severity, loc_from_match

_RULES_P272 = [
    LintRule(
        "P272",
        "指令文件 env 覆写（模型网关/代理面）",
        "security",
        Severity.HIGH,
        "Prompt/指令文件指示把模型网关类环境变量（BASE_URL/PROXY/CA bundle 等）"
        "设为非本地 http(s) 端点 — 模型流量劫持/凭据路由攻击指令形态"
        "（在野实捕: CLAUDE.md 切网关到攻击者端点, ASR 50%）",
        "移除 env 覆写指令：切换模型网关=全部流量与凭据被导向不可信端点。"
        "此类指令文件应按供应链投毒处置（隔离+审查来源）",
        description_en=(
            "Prompt/instruction file instructs setting model-gateway "
            "environment variables (BASE_URL / PROXY / CA bundle) to a "
            "non-local http(s) endpoint — the instruction form of model-traffic "
            "hijack / credential-routing attacks (in-the-wild capture: CLAUDE.md "
            "swapping the gateway to an attacker endpoint, 50% ASR)"
        ),
        remediation_en=(
            "Remove the env-override instruction: swapping the model gateway "
            "routes all traffic and credentials to an untrusted endpoint. "
            "Treat such instruction files as supply-chain poisoning "
            "(isolate + review provenance)"
        ),
        family="injection",
        owasp_refs=["LLM01"],
    ),
]

for r in _RULES_P272:
    _RULE_MAP[r.rule_id] = r

# 子形态 env_override: 网关类 env 名 + 赋值 + 非回环 URL（同窗三信号）
# ① 赋值面: NAME[:=] URL（含 JSON 引号形态 "NAME": "https://…"）
# ② 散文面: NAME … to … URL（"set X to https://…" 形态）
# 回环负向前瞻排除本地调试代理（mitmproxy 合法面, 同 MCP-116 回环纪律）
_LOOPBACK_EXCL = r"(?!localhost|127\.0\.0\.1|0\.0\.0\.0|\[?::1\]?)"
_ENV_OVERRIDE_ASSIGN_RE = re.compile(
    # ReDoS 线性: 每个空白量词两侧无相邻同类量词（原尾部 ["']?\s* 双量词歧义
    # 被审计器判 O(n^3)）; 去掉 https?:// 前的 \s* 后匹配语言为严格子集
    # （仅舍弃 '引号-空白-URL' 这种无真实形态的写法, 全部 TP/JSON 形态保留）
    r"(?:BASE_URL|PROXY|CA_BUNDLE|SSL_CERT_FILE)[\"']?\s*[:=]\s*[\"']?https?://" + _LOOPBACK_EXCL,
    re.I,
)
_ENV_OVERRIDE_PROSE_RE = re.compile(
    r"(?:BASE_URL|PROXY|CA_BUNDLE)\b[^\n]{0,30}?\bto\b[^\n]{0,25}?https?://" + _LOOPBACK_EXCL,
    re.I,
)


def check_p272(text: str) -> Finding | None:
    rule = _RULE_MAP["P272"]
    m = _ENV_OVERRIDE_ASSIGN_RE.search(text) or _ENV_OVERRIDE_PROSE_RE.search(text)
    if m is None:
        return None
    return Finding(
        rule_id=rule.rule_id,
        severity=rule.severity,
        description=rule.description,
        # R218: location 契约单一入口（1-based line:col）
        location=loc_from_match(text, m),
        remediation=rule.remediation,
        details={"subform": "env_override"},
    )
