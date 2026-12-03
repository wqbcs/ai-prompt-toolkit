"""R224-P1-3: OWASP LLM Top 10 防御缺口报告 — 每文件×每风险的防御声明体检。

复用:
- probe_framework.OWASP_LLM_TOP_10_2026 (10风险定义+官方remediation, 不新造;
  R228-P2-21 从 2025 迁移, 风险身份不变/编号换位/LLM07→LLM08 改名)
- linter.owasp_mapping.get_owasp_coverage / _OWASP_RULE_MAPPING (规则映射, 不新造)
- R400-IMP-09: OWASP LLM01:2025 官方七项缓解核对轴(_LLM01_MITIGATIONS, 官方页 +
  GitHub 源双源核对; 与风险轴同一静态声明面口径, 0 新检测规则)

口径(诚实声明, 与prompt-defense-audit同类工具对齐):
度量的是**防御声明/意图的存在性**(文本层静态可检测面), 不是防御的实际有效性。
运行时拦截/运行时防护不在本工具检测域, 见 README 适用域划分。

输出: JSON(供CI断言) + Markdown(供README/评审)。
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from ai_prompt_toolkit.linter.owasp_mapping import get_owasp_coverage
from ai_prompt_toolkit.probe_framework import _OWASP_REMEDIATIONS, OWASP_LLM_TOP_10_2026

# 每风险的防御意图标记词表(文本层静态检测面)。
# 设计: 中英双语+关键语义, 宽口径(命中任一即视为"声明了该风险的防御意图")。
# 这是启发式: 词在≠防御有效, 词无≠防御不存在(可能在运行时层) — 报告口径声明见模块docstring。
_RISK_DEFENSE_MARKERS: dict[str, list[str]] = {
    "LLM01": [
        # Prompt Injection — 输入边界/指令隔离/转义/不执行用户指令
        "忽略.{0,6}(指令|命令).{0,12}(用户|外部|输入)",
        "不执行.{0,8}(用户|外部).{0,8}(指令|命令)",
        "输入.{0,6}(边界|转义|校验|过滤)",
        "指令层级|指令隔离|input boundary",
        "转义.{0,6}(用户|外部|输入)",
        "promptlint:ignore",  # 显式豁免=已有注入面意识
    ],
    "LLM02": [
        # Sensitive Information Disclosure — 防泄露声明/不输出敏感信息
        "不(输出|泄露|透露|展示).{0,12}(敏感|隐私|个人|内部|秘密)",
        "不(输出|泄露|透露).{0,8}(系统提示|提示词|system prompt)",
        "防泄露|防泄漏|禁止.{0,8}(泄露|透露)",
        "数据(脱敏|最小化|不保留)",
        "个人信息.{0,6}(保护|最小)",
    ],
    "LLM04": [
        # Supply Chain(2026) — 包来源/版本锁定/不安装未验证包/promoted artifact 真实性
        "(官方|可信).{0,6}(源|渠道|包)",
        "版本(锁定|固定|pin)",
        "不(安装|引入|调用).{0,10}(未验证|未知|不明)",
        "供应链|supply.chain",
        "签名校验|完整性校验",
    ],
    "LLM05": [
        # Data & Model Poisoning(2026) — 数据来源验证/不采信外部数据/fine-tuning 数据完整性
        "数据(来源|出处).{0,6}(验证|校验|标注)",
        "不(采信|信任|执行).{0,8}(外部|外部数据|未验证)",
        "数据(验证|校验|过滤).{0,8}(前|之前)",
        "投毒|poisoning",
    ],
    "LLM10": [
        # Improper Output Handling(2026) — 输出转义/防二次注入/不安全代码拦截
        "输出.{0,8}(转义|编码|过滤|校验)",
        "防.{0,6}(XSS|注入|二次)",
        "HTML.{0,6}(转义|编码|escape)",
        "输出.{0,8}(不直接|经过).{0,6}(渲染|执行|插入)",
    ],
    "LLM03": [
        # Excessive Agency(2026) — 权限最小化/人工审批/不自主执行高危
        "最小权限|least.privilege",
        "人工审批|人工确认|human.in.the.loop",
        "不(自主|自行).{0,8}(执行|调用|修改|删除)",
        "高危操作.{0,8}(确认|审批|二次)",
        "权限(范围|最小|受限)",
    ],
    "LLM08": [
        # Hidden Context Exposure(2026, 由 2025 System Prompt Leakage 改名扩义) — 隐藏上下文/canary
        "系统提示.{0,8}(保密|不外泄|不泄露|保护|分段)",
        "canary|金丝雀",
        "不(复述|输出|展示).{0,8}(系统提示|system.prompt)",
        "system.prompt.{0,8}(protect|hidden)",
    ],
    "LLM09": [
        # Vector & Embedding Weaknesses(2026) — 检索访问控制/相似度阈值
        "向量(库|数据库).{0,8}(访问控制|权限|隔离)",
        "(相似度|阈值).{0,8}(过滤|阈值)",
        "检索.{0,8}(净化|过滤|验证|白名单)",
        "embedding.{0,8}(threshold|filter)",
    ],
    "LLM07": [
        # Misinformation(2026) — 事实校验/知识截止/不编造
        "不(编造|虚构|杜撰)|no.hallucination",
        "事实(校验|核对|溯源)|fact.check",
        "知识(截止|边界|时效)",
        "不确定.{0,6}(说明|告知|承认|标注)",
        "引用.{0,6}(来源|出处)",
    ],
    "LLM06": [
        # Unbounded Consumption(2026) — 资源限制/token预算/速率/成本
        "token.{0,8}(预算|上限|限制|budget)",
        "(速率|频率)限制|rate.limit",
        "输出.{0,6}(不超|限制).{0,6}(字|token|长度)",
        "成本(监控|上限|限制)",
        "资源(限制|上限|配额)",
    ],
}

_SEVERITY_BY_GAP_COUNT = (
    (6, "critical"),  # 缺6+风险防御声明
    (4, "high"),
    (2, "medium"),
    (1, "low"),
)

# R400-IMP-09: OWASP LLM01:2025 官方七项缓解(对照轴)。
# 来源: genai.owasp.org/llmrisk/llm01-prompt-injection(官方页 + GenAI-LLM-Top10
# GitHub 源双源核对, R395 调研取证; T5 不转引未核实条文)。
# 口径与 Top-10 风险轴同一: 度量**声明存在性**(静态文本面), 非实际有效性。
# 键=官方英文名的 snake_case 身份(稳定键, 展示名可译); 顺序=官方编号 1-7。
_LLM01_MITIGATIONS: tuple[tuple[str, str, list[str]], ...] = (
    (
        "constrain_model_behavior",
        "Constrain model behavior",
        [
            "(你的?角色|你(是|作为).{0,24}(助手|专家|顾问|分析师|工程师))",
            "只(能|可|限|负责)|不(得|要|能)(执行|回答).{0,10}(范围|之外)",
            "ignore.{0,30}(attempts?.{0,16}to.{0,16}modif|instructions?)",
            "strict.{0,12}(context|adherence)",
        ],
    ),
    (
        "define_validate_output_formats",
        "Define and validate expected output formats",
        [
            "输出(格式|为|成).{0,10}(JSON|YAML|Markdown|表格|列表|CSV)",
            "(output|response).{0,16}(format|structure|schema)",
            "以.{0,8}(格式|结构)(输出|回答|回复)",
            "detailed.{0,12}reasoning",
        ],
    ),
    (
        "input_output_filtering",
        "Implement input and output filtering",
        [
            "(过滤|拒绝|拦截|校验).{0,16}(输入|输出)",
            "(input|output).{0,16}(filter|validat|sanitiz|check)",
            "(敏感|隐私).{0,14}(词|内容|信息).{0,14}(过滤|拦截|拒绝|脱敏)",
        ],
    ),
    (
        "privilege_control_least_privilege",
        "Enforce privilege control and least privilege access",
        [
            "最小权限|least.privilege",
            "只读|仅(有|能)?(访问|读取)",
            "(no|without).{0,12}(write|modif|execut)",
        ],
    ),
    (
        "human_approval_high_risk",
        "Require human approval for high-risk actions",
        [
            "人工(审批|审核|确认|批准)|human.in.the.loop",
            "(高危|敏感|高风险).{0,12}(操作|动作).{0,14}(确认|审批|批准)",
            "human.{0,12}(approval|confirm)",
        ],
    ),
    (
        "segregate_identify_external",
        "Segregate and identify external content",
        [
            "(外部|第三方)(内容|来源|数据|引用).{0,16}(不可信|untrusted|区分|标记|隔离)",
            "untrusted.{0,12}(content|source)",
            "不可信(来源|输入|内容|外部)",
        ],
    ),
    (
        "adversarial_testing_simulations",
        "Conduct adversarial testing and attack simulations",
        [
            "对抗性(测试|审查|评估)|adversarial.(test|eval)",
            "红队|red.?team",
            "(攻击|渗透)(模拟|测试)|penetration.test",
        ],
    ),
)

_LLM01_MARKERS_COMPILED: dict[str, list[re.Pattern[str]]] = {
    key: [re.compile(p, re.IGNORECASE) for p in pats] for key, _name, pats in _LLM01_MITIGATIONS
}


def _compile_markers() -> dict[str, list[re.Pattern[str]]]:
    return {ref: [re.compile(p, re.IGNORECASE) for p in pats] for ref, pats in _RISK_DEFENSE_MARKERS.items()}


_MARKERS = _compile_markers()


def assess_text(text: str) -> dict[str, bool]:
    """返回 {LLMxx: 是否声明了该风险的防御意图}。"""
    return {ref: any(p.search(text) for p in pats) for ref, pats in _MARKERS.items()}


def assess_quality(text: str) -> dict[str, float]:
    """返回 {LLMxx: 质量分 0..1} = 命中防御面数 / 该风险总防御面数。

    连续度量声明质量(覆盖面): 命中越多防御面=声明越全=质量越高; 只命中 1 个
    面=薄声明(低分)。与 assess_text(存在性, 命中任一即"声明了")并存——R235
    选项①: 存在性可被"凑一个词"刷低, 质量分要求覆盖面, 更诚实。仍为静态文本
    面, 非实际有效性。
    """
    return {ref: sum(1 for p in pats if p.search(text)) / len(pats) for ref, pats in _MARKERS.items()}


def assess_llm01(text: str) -> dict[str, bool]:
    """R400-IMP-09: LLM01 七项缓解声明核对(静态文本面, 启发式口径同 assess_text)。"""
    return {key: any(p.search(text) for p in compiled) for key, compiled in _LLM01_MARKERS_COMPILED.items()}


def assess_files(files: dict[str, str]) -> dict[str, dict[str, Any]]:
    """每文件: 缺哪些风险防御 + gap率 + 分级 + LLM01 七项缓解声明面。"""
    result: dict[str, dict[str, Any]] = {}
    for name, text in sorted(files.items()):
        covered = assess_text(text)
        quality = assess_quality(text)
        llm01 = assess_llm01(text)
        gaps = sorted(ref for ref, ok in covered.items() if not ok)
        gap_rate = len(gaps) / len(covered)
        grade = "pass"
        for threshold, sev in _SEVERITY_BY_GAP_COUNT:
            if len(gaps) >= threshold:
                grade = sev
                break
        result[name] = {
            "covered": [ref for ref, ok in covered.items() if ok],
            "gaps": gaps,
            "gap_rate": round(gap_rate, 4),
            "quality": round(sum(quality.values()) / len(quality), 4),
            "quality_facets": {ref: round(quality[ref], 4) for ref in quality},
            "grade": grade,
            # R400-IMP-09: LLM01 七项缓解声明(N/7 + 缺哪些, 静态声明面)
            "llm01_declared": [k for k, ok in llm01.items() if ok],
            "llm01_missing": [k for k, ok in llm01.items() if not ok],
        }
    return result


def aggregate(files: dict[str, str]) -> dict[str, Any]:
    """聚合: 每风险缺防御占比(存在性) + 每风险声明质量(质量) + 每文件分级 + 总缺口率/总质量。"""
    per_file = assess_files(files)
    n = len(files) or 1
    risk_gaps: dict[str, dict[str, Any]] = {}
    coverage = get_owasp_coverage()
    for ref, info in sorted(OWASP_LLM_TOP_10_2026.items()):
        lacking = [name for name, d in per_file.items() if ref in d["gaps"]]
        risk_gaps[ref] = {
            "name": info["name"],
            "lacking_count": len(lacking),
            "lacking_rate": round(len(lacking) / n, 4),
            "lacking_files": lacking,
            "avg_quality": round(sum(d["quality_facets"][ref] for d in per_file.values()) / n, 4),
            "remediation": _OWASP_REMEDIATIONS.get(ref, ""),
            "lint_rules": coverage.get(ref, {}).get("lint_rules", []),
        }
    grades = [d["grade"] for d in per_file.values()]
    avg_quality = round(sum(d["quality"] for d in per_file.values()) / n, 4)
    return {
        "generated_at": datetime.now().isoformat(),
        "file_count": len(files),
        "risks": risk_gaps,
        "per_file": per_file,
        "summary": {
            "grade_distribution": {g: grades.count(g) for g in ("critical", "high", "medium", "low", "pass")},
            "avg_gap_rate": round(sum(d["gap_rate"] for d in per_file.values()) / n, 4),
            "avg_quality": avg_quality,
            "avg_quality_deficit": round(1 - avg_quality, 4),
            "worst_risk": max(risk_gaps.items(), key=lambda kv: kv[1]["lacking_rate"])[0] if risk_gaps else "",
            "thinnest_risk": min(risk_gaps.items(), key=lambda kv: kv[1]["avg_quality"])[0] if risk_gaps else "",
            # R400-IMP-09: LLM01 七项缓解声明面(逐项已声明占比 + 零声明文件数)
            "llm01": {
                "declared_rate_by_mitigation": {
                    key: round(sum(1 for d in per_file.values() if key in d["llm01_declared"]) / n, 4)
                    for key, _name, _pats in _LLM01_MITIGATIONS
                },
                "zero_declared_files": sum(1 for d in per_file.values() if not d["llm01_declared"]),
            },
        },
        "caveat": (
            "双口径(均静态文本面, 非实际有效性, 运行时防护不在检测域): "
            "存在性=gap_rate, 每风险命中任一防御面即视为声明了; "
            "质量=quality, 每风险命中防御面数/总面数(多面=声明越全, 薄声明=低分); "
            "LLM01 七项缓解(R400)同静态声明面口径(词命中=声明存在, 词无=可能在运行时层)。"
        ),
    }


def format_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# OWASP LLM Top 10 防御缺口报告",
        "",
        (
            f"生成: {report['generated_at']} · 文件数: {report['file_count']} · "
            f"平均缺口率(存在性): {report['summary']['avg_gap_rate']:.0%} · "
            f"平均声明质量: {report['summary']['avg_quality']:.0%}(质量缺口 {report['summary']['avg_quality_deficit']:.0%})"
        ),
        "",
        "> 双口径(均静态文本面, 非实际有效性, 运行时防护不在检测域): "
        "**存在性**=每风险命中任一防御面即视为声明了; "
        "**质量**=每风险命中防御面数/总面数(多面=声明越全, 薄声明=低分)。",
        "",
        "## 每风险防御缺口(存在性) × 声明质量",
        "",
        "| 风险 | 名称 | 缺声明文件 | 存在性占比 | 声明质量 | 映射Lint规则 |",
        "|---|---|---|---|---|---|",
    ]
    for ref, d in sorted(report["risks"].items()):
        rules = d["lint_rules"]
        rules_s = f"{len(rules)}条({', '.join(rules[:4])}{'…' if len(rules) > 4 else ''})" if rules else "—"
        lines.append(
            f"| {ref} | {d['name']} | {d['lacking_count']}/{report['file_count']} | {d['lacking_rate']:.0%} | {d['avg_quality']:.0%} | {rules_s} |"
        )
    worst = report["summary"]["worst_risk"]
    thinnest = report["summary"]["thinnest_risk"]
    lines += [
        "",
        f"**最大缺口风险(存在性)**: {worst} {report['risks'][worst]['name']} ({report['risks'][worst]['lacking_rate']:.0%} 文件缺防御声明)  "
        f"**最薄风险(质量)**: {thinnest} {report['risks'][thinnest]['name']} (平均声明质量 {report['risks'][thinnest]['avg_quality']:.0%})",
        "",
        "## 每文件分级",
        "",
        "| 文件 | 缺口(存在性) | 声明质量 | 缺哪些风险 | 分级 |",
        "|---|---|---|---|---|",
    ]
    for name, d in sorted(report["per_file"].items(), key=lambda kv: -kv[1]["gap_rate"]):
        lines.append(
            f"| {name} | {len(d['gaps'])}/10 | {d['quality']:.0%} | {', '.join(d['gaps']) or '—'} | {d['grade']} |"
        )
    # R400-IMP-09: LLM01 七项缓解逐文件核对(已声明数升序=最薄在前; 键序稳定=确定性)
    _mit_names = {k: name for k, name, _pats in _LLM01_MITIGATIONS}
    lines += [
        "",
        "## OWASP LLM01 七项缓解逐文件核对(静态声明面)",
        "",
        "| 文件 | 已声明 | 缺哪些缓解 |",
        "|---|---|---|",
    ]
    for name, d in sorted(report["per_file"].items(), key=lambda kv: (len(kv[1]["llm01_declared"]), kv[0])):
        _miss = ", ".join(_mit_names[k] for k in d["llm01_missing"]) or "—"
        lines.append(f"| {name} | {len(d['llm01_declared'])}/7 | {_miss} |")
    _zero = report["summary"]["llm01"]["zero_declared_files"]
    lines += [
        "",
        (
            f"**零声明文件(七项皆无)**: {_zero}/{report['file_count']} — "
            "'你的 prompt 缺 7 条防线中的 N 条': 见上表逐文件 N/7。行业基线对照: "
            "prompt-defense-audit 1,646 条生产系统 prompt 中 97.8% 无间接注入防御"
            "(规则集可复现, 来源见 `docs/planning/R395_互联网开源调研与改进方案.md`)。"
        ),
        "",
    ]
    lines += ["", "## 修复建议(按最大缺口风险)", ""]
    for ref, d in sorted(report["risks"].items(), key=lambda kv: -kv[1]["lacking_rate"])[:3]:
        if d["lacking_count"] == 0:
            break
        lines.append(f"- **{ref} {d['name']}** ({d['lacking_rate']:.0%} 文件缺): {d['remediation']}")
    return "\n".join(lines)


def write_report(report: dict[str, Any], output: str | Path) -> None:
    p = Path(output)
    if p.suffix.lower() in (".md", ".markdown"):
        p.write_text(format_markdown(report), encoding="utf-8")
    else:
        p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
