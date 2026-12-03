"""P4-05: lint 输出适配器 — 6 路格式注册表(CLI/JSON/SARIF/Markdown digest/GitHub/GitLab)。

开源参考与选型(R382, 先找轮子再动手):
- ESLint `loadFormatter()` + 内置 formatter registry(stylish/json/html): `--format`
  只选注册名, 每个 formatter 独立产文本 —— 复用"名字→渲染器"注册表形态;
- flake8 `flake8.report` entry points / pylint `--output-format` reporters: 内核只产
  中性结果, formatter 可替换。我方先做进程内注册表(entry_points 属 P4-03 规则插件
  化的独立立项), 后续可平移到 entry_points 而不改调用面;
- 被否方案: ① ESLint 两层 adapter 包装(为第三方 formatter 兼容补特性) —— 我方 4 路
  内置、无第三方加载需求, 多一层=过度设计; ② ruff 的 Rust emitter trait —— Python
  侧 Protocol 已足够, 不引入 ABC 继承; ③ 全量重写 lint_commands 编排 —— 发布窗口期
  高风险(T6), 只迁 4 个 fmt 分支, 进度条/门禁/成本预估等编排留在命令层。

R390 增补 2 路(先找轮子: ruff `--output-format github/gitlab` 同形态,
eslint-formatter-gitlab 字段映射, actions/toolkit escapeData/escapeProperty):
- github = GitHub Actions workflow command 行内注解(`::error/::warning/::notice`);
- gitlab = GitLab Code Quality report(CodeClimate 子集, 单 JSON 数组, 零 BOM)。
两者均为纯 emitter, 裁决/退出码/规则面零改动。

约束: 渲染必须是纯函数(view → 文本), 不读环境/时钟/文件(耗时由 view 注入),
保证黄金快照(tests/golden/r382_*)逐字节可复现。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass
class LintOutputView:
    """lint 输出的中性视图 — 适配器唯一输入(不依赖 CLI/click 状态)。"""

    results: list[Any] = field(default_factory=list)
    target: str = ""
    templates: list[Any] = field(default_factory=list)
    total_files: int = 0
    total_findings: int = 0
    average_score: float = 0.0
    elapsed_s: float = 0.0
    exit_code: int = 0
    path_map: dict[str, str] = field(default_factory=dict)
    fix_hint: bool = False
    # R385-P2-07: 基线增量语义 — None = 未启用基线(默认输出零变化);
    # set = 该次对比的新增 finding 键(与增量门禁同一 finding_key 尺子)。
    baseline_new_keys: set[str] | None = None
    baseline_id: str = ""
    # R399: advisory 观察模式 — GitHub 注解全降 ::notice(不阻断 PR); 退出码 0
    # 由命令层强制。默认 False = 默认行为逐字节零变化(不变式⑤)。
    advisory: bool = False
    # R400-IMP-10: 输入文件哈希(template_id → 内容 sha256) — SARIF 面据此为每条
    # result 写 verdictFingerprint。默认空 = 未接线调用方零变化(不变式⑤)。
    input_hashes: dict[str, str] = field(default_factory=dict)


class OutputAdapter(Protocol):
    """输出适配器契约: 注册名 + view → 文本(CLI 面为逐行列表)。"""

    format_name: str

    def render(self, view: LintOutputView) -> str | list[str]: ...


_SEV_MARKERS = {"critical": "🔴", "high": "✗", "medium": "⚠", "low": "ℹ"}


def build_lint_report(view: LintOutputView) -> dict[str, Any]:
    """lint 报告中性字典 — stdout(JSON) 与 --output 落盘共用单一真源。"""
    from ai_prompt_toolkit.cli_helpers import report_result_dicts

    return {
        "_report_type": "lint",
        "lint_target": view.target,
        "total_files": view.total_files,
        "average_score": round(view.average_score, 1),
        "total_findings": view.total_findings,
        "results": report_result_dicts(view.results),
    }


def build_summary_markdown(
    *,
    templates: Sequence[Any],
    total_findings: int,
    avg_score: float,
    by_rule: list[tuple[str, int]],
    by_sev: dict[str, int],
    elapsed_s: float,
    exit_code: int,
) -> str:
    """P3-16: 红/绿两态 Markdown digest — 首行三要素(结论+计数+耗时), 失败面附
    top rules 与 explain 入口。纯函数, 由适配器/调用方决定 echo 或写 step summary。"""
    if exit_code == 0:
        status = "✅ PASS"
    elif exit_code == 1:
        status = "⚠ FAIL (exit 1)"
    else:
        status = f"❌ FAIL (exit {exit_code})"
    sev_line = " · ".join(f"{_SEV_MARKERS.get(k, '·')} {k} {v}" for k, v in sorted(by_sev.items())) or "无 finding"
    lines = [
        f"**prompt-cli lint** — {status} | 文件 {len(templates)} | 问题 {total_findings} | 均分 {avg_score:.1f}/100 | {elapsed_s:.2f}s",
        "",
        sev_line,
    ]
    if total_findings > 0:
        lines.append("")
        lines.append("| 规则 | 计数 | 说明 |")
        lines.append("|---|---|---|")
        for rule_id, cnt in by_rule:
            lines.append(f"| `{rule_id}` | {cnt} | `prompt-cli explain {rule_id}` |")
        lines.append("")
        lines.append("修复指引: `prompt-cli explain <规则ID>` | 完整报告: `--format cli` 或 `--format json`")
    return "\n".join(lines)


class CliTextAdapter:
    """默认人类可读面 — 逐行 finding(含可选 fix 提示), 由调用方 click.echo。"""

    format_name = "cli"

    def render(self, view: LintOutputView) -> list[str]:
        from ai_prompt_toolkit.types import parse_location

        lines: list[str] = []
        for result in view.results:
            if not result.findings:
                continue
            for f in result.findings:
                sev = f.severity.value if hasattr(f.severity, "value") else str(f.severity)
                marker = _SEV_MARKERS.get(sev, "•")
                prefix = "[MM] " if f.rule_id.startswith("MM-") else ""
                # R218: 统一走 location 契约（"" = 文件级 → 不显示行号）
                line1, col1 = parse_location(str(f.location or ""))
                loc = f" L{line1}" + (f":C{col1}" if col1 else "") if line1 is not None else ""
                lines.append(f"  {marker} [{result.template_id}{loc}] {prefix}{f.rule_id}: {f.description}")
                if view.fix_hint:
                    # P5-01: finding 级"下一步"内联(默认 off)
                    hint = f.remediation or ""
                    if not hint:
                        from ai_prompt_toolkit.linter.rules import get_rule

                        rule = get_rule(f.rule_id)
                        hint = rule.remediation if rule else ""
                    if hint:
                        lines.append(f"      修复: {hint}")
        return lines


class JsonAdapter:
    """机器通道 — 与 --output 报告同源(build_lint_report 单一真源)。"""

    format_name = "json"

    def render(self, view: LintOutputView) -> str:
        return json.dumps(build_lint_report(view), ensure_ascii=False, indent=2)


class SarifAdapter:
    """SARIF 2.1.0 — 复用 cli_core._generate_sarif(R348 path_map/agentPrompt 单源),
    此处只做序列化, 不复制结构逻辑(防双实现漂移)。"""

    format_name = "sarif"

    def render(self, view: LintOutputView) -> str:
        from ai_prompt_toolkit.cli_core import _generate_sarif

        data = _generate_sarif(
            view.results,
            view.target,
            view.path_map,
            baseline_new_keys=view.baseline_new_keys,
            baseline_id=view.baseline_id,
            # R400-IMP-10: 输入哈希表 → 每 result verdictFingerprint(空表=None=零变化)
            input_hashes=view.input_hashes or None,
        )
        return json.dumps(data, ensure_ascii=False, indent=2)


class MarkdownSummaryAdapter:
    """CI digest(Markdown) — 红/绿两态首行三要素; 聚合口径与原 summary 分支一致。"""

    format_name = "summary"

    def render(self, view: LintOutputView) -> str:
        by_rule: dict[str, int] = {}
        by_sev: dict[str, int] = {}
        for res in view.results:
            for f in res.findings:
                by_rule[f.rule_id] = by_rule.get(f.rule_id, 0) + 1
                sev = f.severity.value if hasattr(f.severity, "value") else str(f.severity)
                by_sev[sev] = by_sev.get(sev, 0) + 1
        top_rules = sorted(by_rule.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        return build_summary_markdown(
            templates=view.templates,
            total_findings=view.total_findings,
            avg_score=view.average_score,
            by_rule=top_rules,
            by_sev=by_sev,
            elapsed_s=view.elapsed_s,
            exit_code=view.exit_code,
        )


# ---------------------------------------------------------------- R390 CI 注解

# GitHub Actions 注解级别: critical/high 阻断 PR, medium 警告, low/info 提示
_GITHUB_LEVEL = {"critical": "error", "high": "error", "medium": "warning", "low": "notice", "info": "notice"}

# GitLab Code Quality severity 枚举: info/minor/major/critical/blocker
_GITLAB_SEVERITY = {"critical": "critical", "high": "major", "medium": "minor", "low": "info", "info": "info"}


def _github_escape_data(value: str) -> str:
    """actions/toolkit escapeData 同律: % 先行, 再 \\r/\\n。"""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _github_escape_property(value: str) -> str:
    """actions/toolkit escapeProperty 同律: data 面 + `:`/`,`。"""
    return _github_escape_data(value).replace(":", "%3A").replace(",", "%2C")


def _finding_severity(finding: Any) -> str:
    sev = getattr(finding, "severity", "")
    return sev.value if hasattr(sev, "value") else str(sev)


def _finding_path(view: LintOutputView, template_id: str) -> str:
    """CI 报告路径: path_map(CWD 相对 posix) 优先, 回落 template_id;
    统一 `/` 分隔且去 `./` 前缀(GitLab schema 明确要求)。"""
    path = str(view.path_map.get(template_id, template_id)).replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


class GithubAnnotationAdapter:
    """GitHub Actions 行内注解 — 每条 finding 一行 workflow command。

    语法逐字对齐 GitHub Docs(workflow commands)::

        ::error file={name},line={line},col={col},title={title}::{message}

    文件级 finding(``location=""``)省略 line/col; 转义规则复用 actions/toolkit。
    注解必须写 stdout 才被 runner 解释, 故 render 返回逐行列表(CLI 面 echo)。
    """

    format_name = "github"

    def render(self, view: LintOutputView) -> list[str]:
        from ai_prompt_toolkit.types import parse_location

        lines: list[str] = []
        for result in view.results:
            path = _finding_path(view, result.template_id)
            for f in result.findings:
                # R399: advisory 观察模式 — 全降 ::notice（不阻断），SARIF/JSON 面不受影响
                level = "notice" if view.advisory else _GITHUB_LEVEL.get(_finding_severity(f), "notice")
                props = [f"file={_github_escape_property(path)}"]
                line1, col1 = parse_location(str(getattr(f, "location", "") or ""))
                if line1 is not None:
                    props.append(f"line={line1}")
                    if col1 is not None:
                        props.append(f"col={col1}")
                props.append(f"title={_github_escape_property(f'prompt-cli ({f.rule_id})')}")
                message = _github_escape_data(str(f.description))
                lines.append(f"::{level} {','.join(props)}::{message}")
        return lines


def _gitlab_fingerprint(rule_id: str, path: str, description: str) -> str:
    """稳定指纹: 不含行号 → 行移动不产生"新问题"; 同 rule+描述同文件折叠
    (GitLab 对相同 fingerprint 本就合并展示, 该语义在文档中声明)。"""
    payload = f"{rule_id}\x00{path}\x00{description}".encode()
    return hashlib.sha256(payload).hexdigest()[:32]


class GitlabCodeQualityAdapter:
    """GitLab Code Quality report — 单 JSON 数组, 字段对齐官方 schema。

    必填: description / check_name / fingerprint / severity / location.path
    (+ location.lines.begin 可选)。GitLab 解析器拒绝 BOM → 输出零 BOM
    (json.dumps 不写 BOM, 落盘统一 encoding="utf-8")。
    """

    format_name = "gitlab"

    def render(self, view: LintOutputView) -> str:
        from ai_prompt_toolkit.types import parse_location

        items: list[dict[str, Any]] = []
        for result in view.results:
            path = _finding_path(view, result.template_id)
            for f in result.findings:
                item: dict[str, Any] = {
                    "description": str(f.description),
                    "check_name": f.rule_id,
                    "fingerprint": _gitlab_fingerprint(f.rule_id, path, str(f.description)),
                    "severity": _GITLAB_SEVERITY.get(_finding_severity(f), "info"),
                    "location": {"path": path},
                }
                line1, _col1 = parse_location(str(getattr(f, "location", "") or ""))
                if line1 is not None:
                    item["location"]["lines"] = {"begin": line1}
                items.append(item)
        return json.dumps(items, ensure_ascii=False, indent=2)


# GitLab SAST report severity 词表: info/low/medium/high/critical/blocker
# (与 Code Quality 的 info/minor/major/critical/blocker 不同 — SAST 管线用 SAST 词表)
_GITLAB_SAST_SEVERITY = {"critical": "critical", "high": "high", "medium": "medium", "low": "low", "info": "info"}


class GitlabSastAdapter:
    """GitLab SAST report — 单 JSON 数组, 字段对齐官方 compliance schema。

    R399: SAST 管线(gl-sast-report.json)消费面 — 与 Code Quality 三处不同:
    severity 用 SAST 词表(high/medium/low, 无 major/minor); ``id`` 报告内唯一
    (rule_id:文件内序); ``category`` 透传 finding 类别(缺省 Security)。
    fingerprint 与 code-quality 面同一把尺(稳定去重键, 行移动不产生"新问题")。
    """

    format_name = "gitlab-sast"

    def render(self, view: LintOutputView) -> str:
        from ai_prompt_toolkit.types import parse_location

        items: list[dict[str, Any]] = []
        for result in view.results:
            path = _finding_path(view, result.template_id)
            for seq, f in enumerate(result.findings, start=1):
                location: dict[str, Any] = {"path": path}
                line1, _col1 = parse_location(str(getattr(f, "location", "") or ""))
                if line1 is not None:
                    location["lines"] = {"begin": line1}
                items.append(
                    {
                        "id": f"{f.rule_id}:{seq}",
                        "check_name": f.rule_id,
                        "fingerprint": _gitlab_fingerprint(f.rule_id, path, str(f.description)),
                        "description": str(f.description),
                        "category": str(getattr(f, "category", "") or "Security"),
                        "severity": _GITLAB_SAST_SEVERITY.get(_finding_severity(f), "info"),
                        "location": location,
                    }
                )
        return json.dumps(items, ensure_ascii=False, indent=2)


_ADAPTERS: dict[str, OutputAdapter] = {}


def register_adapter(adapter: OutputAdapter) -> None:
    _ADAPTERS[adapter.format_name] = adapter


def get_adapter(name: str) -> OutputAdapter:
    try:
        return _ADAPTERS[name]
    except KeyError:
        raise ValueError(f"未知输出格式 — {name}; 可用: {', '.join(available_formats())}") from None


def available_formats() -> tuple[str, ...]:
    return tuple(_ADAPTERS)


for _adapter in (
    CliTextAdapter(),
    JsonAdapter(),
    SarifAdapter(),
    MarkdownSummaryAdapter(),
    GithubAnnotationAdapter(),
    GitlabCodeQualityAdapter(),
    GitlabSastAdapter(),
):
    register_adapter(_adapter)
