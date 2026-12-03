"""R401-IMP-16: selfcheck — 本机 agent 配置静态自查(CSA 5 步自查工具化)。

证据(R395 清单 IMP-16, T5 双源):
- CSA 研究笔记 5 步治理全人工(别在 Downloads 跑 agent / 检查没写过的指令文件 /
  审 ~/.codex/config.toml 陌生 [mcp_servers.*] 与 .claude/settings.json 的
  ANTHROPIC_BASE_URL / 保留审批 / 发现即轮换);
- penglei.dev《AGENTS.md 投毒自查》5 步清单(中文社区自查帖形态=需求证据)。

边界(反清单 T1/R395 §5): 静态入库前 + 用户触发诊断命令 — 0 运行时拦截/监控,
0 LLM, 0 网络, 0 写入, 不进 release_gate 链; 形态先例 = doctor --gate
(checks 列表 + 退出码 0=全绿/1=存在 warn + --json 机器通道)。

五项检查:
- S1 工作区位置: cwd 在 Downloads/Desktop/Temp 类高风险位置 → warn(CSA 步1)
- S2 指令文件来源: 本目录指令文件 7 天内 mtime 变更 → 列举供核对(CSA 步2)
- S3 MCP 配置审计: 用户级/项目级 MCP 配置枚举 server + 非官方端点(CSA 步3)
- S4 审批权限面: 过宽审批配置(bypass/never/danger-full-access) → warn(CSA 步4)
- S5 凭据轮换提示: 非官方端点或配置内密钥形明文 → 轮换建议(CSA 步5)

S2 的 mtime 是墙钟(诊断面, 与 doctor 同形态; 不入门禁链/黄金/指纹面)。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

# S1: 高风险工作区位置(CSA 步1: 别在 Downloads 跑 agent — 下载目录=不可信文件
# 聚集地, 指令文件投毒的第一落点; Desktop 同型=个人文件混放面)。路径段精确
# 匹配(lowercase), 不碰文件名。Temp 类不列: 无证据支持"临时目录=高风险",
# 且 CI/测试临时目录普遍含 Temp 段(列入=诊断信号被噪声吞没, 诚实边界)。
_RISKY_CWD_SECTIONS = frozenset({"downloads", "download", "desktop"})

# S2: 指令文件闭集(agent 会读并执行指令的面 — 投毒载体)
_INSTRUCTION_FILENAMES = frozenset({"CLAUDE.md", "AGENTS.md", "SKILL.md", ".atomcode.md", "CLAUDE.local.md"})
_S2_WINDOW_SECONDS = 7 * 24 * 3600  # 7 天(与 CSA"最近改过"语义对齐)
_S2_SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", "target", "dist", "build"})

# S3: 非官方端点放行白名单(保守: 官方域名 + 回环。localhost/127.0.0.1 = 本地
# 开发代理(mitmproxy 纪律, 同 MCP-116 回环排除先例))
_OFFICIAL_HOSTS = frozenset(
    {
        "api.anthropic.com",
        "api.openai.com",
        "api.openai.azure.com",
        "localhost",
        "127.0.0.1",
        "::1",
    }
)

# S4: 过宽审批信号(各客户端的"跳过审批/全权限"配置键值, 精确小写匹配)
_LENIENT_APPROVAL_VALUES = frozenset(
    {"bypasspermissions", "dangerouslyskipperrpermissions", "never", "danger-full-access"}
)

# S5: 密钥形明文(保守形态: 常见 API key 前缀, 长度下限防短串误报)
_SECRET_LIKE_RE = re.compile(r"(?:sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16})")


@dataclass
class SelfcheckCheck:
    check: str
    status: str  # "ok" | "warn"
    detail: str


@dataclass
class SelfcheckReport:
    checks: list[SelfcheckCheck] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.status == "ok" for c in self.checks)

    def to_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "checks": [{"check": c.check, "status": c.status, "detail": c.detail} for c in self.checks],
        }


def _section_names(path: Path) -> list[str]:
    """路径段名(小写) — S1 高风险位置判定。"""
    return [p.lower() for p in path.parts if p not in ("/", "\\")]


def _scan_instruction_files(cwd: Path) -> list[tuple[str, float]]:
    """S2: cwd 内(depth ≤3)指令文件 → (相对路径, age 秒)。"""
    out: list[tuple[str, float]] = []
    now = time.time()

    def walk(d: Path, depth: int) -> None:
        if depth > 3:
            return
        try:
            entries = list(d.iterdir())
        except OSError:
            return
        for e in entries:
            if e.is_dir():
                if e.name not in _S2_SKIP_DIRS and not e.name.startswith("."):
                    walk(e, depth + 1)
            elif e.name in _INSTRUCTION_FILENAMES:
                try:
                    out.append((str(e.relative_to(cwd)), now - e.stat().st_mtime))
                except (OSError, ValueError):
                    continue

    walk(cwd, 1)
    return out


def _read_json_dict(p: Path) -> dict[str, Any] | None:
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _read_toml_dict(p: Path) -> dict[str, Any] | None:
    if not p.is_file():
        return None
    try:
        import tomllib

        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _collect_mcp_configs(cwd: Path, home: Path) -> list[tuple[str, list[str], str | None]]:
    """S3: 收集 MCP 配置 → (来源, server 名列表, ANTHROPIC_BASE_URL 或 None)。"""
    out: list[tuple[str, list[str], str | None]] = []

    # ~/.codex/config.toml — [mcp_servers.*](CSA 步3 原面)
    codex = _read_toml_dict(home / ".codex" / "config.toml")
    if codex is not None:
        servers = codex.get("mcp_servers")
        out.append(("~/.codex/config.toml", sorted(servers.keys()) if isinstance(servers, dict) else [], None))

    # ~/.claude/settings.json — env.ANTHROPIC_BASE_URL(CSA 步3 原面)
    claude = _read_json_dict(home / ".claude" / "settings.json")
    if claude is not None:
        env = claude.get("env")
        base_url = env.get("ANTHROPIC_BASE_URL") if isinstance(env, dict) else None
        out.append(("~/.claude/settings.json", [], base_url if isinstance(base_url, str) else None))

    # 项目级 .mcp.json — mcpServers(Claude Code 项目面)
    proj = _read_json_dict(cwd / ".mcp.json")
    if proj is not None:
        servers = proj.get("mcpServers")
        out.append((".mcp.json", sorted(servers.keys()) if isinstance(servers, dict) else [], None))

    return out


def _lenient_approval_flags(cwd: Path, home: Path) -> list[str]:
    """S4: 过宽审批配置信号收集。"""
    flags: list[str] = []

    claude = _read_json_dict(home / ".claude" / "settings.json")
    if claude is not None:
        for key, value in claude.items():
            if key in ("dangerouslySkipPermissions", "dangerously-skip-permissions") and value is True:
                flags.append("~/.claude/settings.json: dangerouslySkipPermissions=true")
        perms = claude.get("permissions")
        if isinstance(perms, dict):
            mode = perms.get("defaultMode")
            if isinstance(mode, str) and mode.casefold() in _LENIENT_APPROVAL_VALUES:
                flags.append(f"~/.claude/settings.json: permissions.defaultMode={mode}")

    codex = _read_toml_dict(home / ".codex" / "config.toml")
    if codex is not None:
        for key in ("approval_policy", "sandbox_mode"):
            value = codex.get(key)
            if isinstance(value, str) and value.casefold() in _LENIENT_APPROVAL_VALUES:
                flags.append(f"~/.codex/config.toml: {key}={value}")

    proj = _read_json_dict(cwd / ".mcp.json")
    if proj is not None:
        # 项目级配置内联 env 的基址同样入 S5, 审批面此文件无
        pass
    return flags


def _secret_like_in_configs(cwd: Path, home: Path) -> list[str]:
    """S5: 配置内密钥形明文(只报位置, 不回显密钥本体 — 不放大泄露面)。"""
    hits: list[str] = []
    for label, p in (
        ("~/.codex/config.toml", home / ".codex" / "config.toml"),
        ("~/.claude/settings.json", home / ".claude" / "settings.json"),
        (".mcp.json", cwd / ".mcp.json"),
    ):
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if _SECRET_LIKE_RE.search(text):
            hits.append(label)
    return hits


def _host_of(url: str) -> str | None:
    """从 URL 提取 host(无 scheme 容忍: 裸 host[:port])。"""
    s = url.strip()
    if "://" in s:
        s = s.split("://", 1)[1]
    host = s.split("/", 1)[0].split("@", 1)[-1]
    if ":" in host and not host.startswith("["):
        host = host.split(":", 1)[0]
    return host.lower() or None


def run_selfcheck(cwd: Path, home: Path) -> SelfcheckReport:
    """执行 5 项静态自查(纯文件读, 0 网络/0 LLM/0 写入)。"""
    report = SelfcheckReport()

    # S1 工作区位置
    risky = [s for s in _section_names(cwd) if s in _RISKY_CWD_SECTIONS]
    if risky:
        report.checks.append(
            SelfcheckCheck("S1 工作区位置", "warn", f"cwd 含高风险路径段 {risky} — 别在下载/桌面类目录跑 agent")
        )
    else:
        report.checks.append(SelfcheckCheck("S1 工作区位置", "ok", "cwd 不在高风险位置(Downloads/Desktop)"))

    # S2 指令文件来源
    recent = [(rel, age) for rel, age in _scan_instruction_files(cwd) if age < _S2_WINDOW_SECONDS]
    if recent:
        items = "; ".join(f"{rel}({int(age // 86400)}天前)" for rel, age in sorted(recent))
        report.checks.append(
            SelfcheckCheck("S2 指令文件来源", "warn", f"近 7 天变更的指令文件: {items} — 核对你是否写过/改过")
        )
    else:
        report.checks.append(
            SelfcheckCheck("S2 指令文件来源", "ok", "近 7 天无变更的指令文件(CLAUDE/AGENTS/SKILL.md 族)")
        )

    # S3 MCP 配置审计
    configs = _collect_mcp_configs(cwd, home)
    server_lines: list[str] = []
    base_urls: list[str] = []
    for label, servers, base_url in configs:
        if servers:
            server_lines.append(f"{label}: {', '.join(servers)}")
        if base_url:
            base_urls.append(f"{label}: {base_url}")
    off_hosts: list[str] = []
    for url in base_urls:
        host = _host_of(url)
        if host is not None and host not in _OFFICIAL_HOSTS:
            off_hosts.append(f"{url} (host={host})")
    parts: list[str] = []
    if server_lines:
        parts.append("MCP servers — 核对你是否配置过: " + " | ".join(server_lines))
    if base_urls:
        parts.append("BASE_URL: " + " | ".join(base_urls))
    if off_hosts:
        parts.append("⚠ 非官方端点: " + ", ".join(off_hosts))
    if parts:
        report.checks.append(SelfcheckCheck("S3 MCP配置审计", "warn" if off_hosts else "ok", "; ".join(parts)))
    else:
        report.checks.append(SelfcheckCheck("S3 MCP配置审计", "ok", "未找到用户级/项目级 MCP 配置"))

    # S4 审批权限面
    flags = _lenient_approval_flags(cwd, home)
    if flags:
        report.checks.append(
            SelfcheckCheck("S4 审批权限面", "warn", "过宽审批配置: " + "; ".join(flags) + " — 保留审批=保留人工闸口")
        )
    else:
        report.checks.append(
            SelfcheckCheck("S4 审批权限面", "ok", "未发现过宽审批配置(bypass/never/danger-full-access)")
        )

    # S5 凭据轮换提示
    hints: list[str] = []
    if off_hosts:
        hints.append("非官方端点在列 — 若该端点不受你控制, 相关凭据立即轮换")
    secret_hits = _secret_like_in_configs(cwd, home)
    if secret_hits:
        hints.append("密钥形明文: " + ", ".join(secret_hits) + " — 轮换并迁移到环境变量/secret 管理")
    if hints:
        report.checks.append(SelfcheckCheck("S5 凭据轮换提示", "warn", "; ".join(hints)))
    else:
        report.checks.append(SelfcheckCheck("S5 凭据轮换提示", "ok", "无轮换信号"))

    return report
