"""LSP服务端 — VS Code实时Lint集成

P2-01: 编辑Prompt时实时Lint+评分，debounce 300ms
- 基于pygls实现LSP协议
- textDocument/didChange 触发Lint
- textDocument/publishDiagnostics 发布诊断
- 自定义prompt/score 通知评分变更

参考: vscode-markdownlint / ESLint Server
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

_HAS_LSP = False
_LSP_IMPORT_ERROR: str | None = None
try:
    from lsprotocol import types as lsp
    from pygls.server import LanguageServer

    _HAS_LSP = True
except ImportError as _e:
    # R332: 记录真实导入错误——"未装 pygls" 与 "装了 pygls 2.x(无 1.x LanguageServer API)"
    # 是两回事, create_lsp_server 据此给准确提示, 不静默降级为误导性"请安装"(降级不得静默)
    _LSP_IMPORT_ERROR = str(_e)


_DEBOUNCE_MS = 300


def _finding_range(line1: int | None, col1: int | None, lines: list[str]) -> dict[str, Any]:
    """location 契约(1-based) → LSP range(0-based)。

    - 文件级(line1=None) → 首行 0 宽标记 (0,0)-(0,0): 不猜行, 不硬编码覆盖固定宽度
    - 越界列(col1 > 行长度, 来自 legacy/外部 location) → start 收敛到行尾,
      防 start.character 超出行长度被客户端映射到下一行(LSP 跨行的唯一成因;
      end ≤ line_len 是全行 range 的标准表示, 不跨行)
    - end 宽度上限 20 字符(诊断高亮收敛, 不覆盖整段)
    """
    if line1 is None:
        return {
            "start": {"line": 0, "character": 0},
            "end": {"line": 0, "character": 0},
        }
    line = max(0, line1 - 1)
    line_len = len(lines[line]) if line < len(lines) else 0
    char = min(max(0, (col1 or 1) - 1), line_len)
    char_end = max(char, min(line_len, char + max(1, min(20, line_len - char))))
    return {
        "start": {"line": line, "character": char},
        "end": {"line": line, "character": char_end},
    }


def _lint_to_diagnostics(text: str) -> list[dict[str, Any]]:
    from ai_prompt_toolkit.linter.linter import PromptLinter
    from ai_prompt_toolkit.types import Severity, parse_location

    linter = PromptLinter()
    result = linter.lint("realtime", text)

    diagnostics = []
    sev_map = {
        Severity.CRITICAL: 1,
        Severity.HIGH: 1,
        Severity.MEDIUM: 2,
        Severity.LOW: 3,
        Severity.INFO: 3,
    }

    lines = text.split("\n")

    for finding in result.findings:
        # R218: 统一走 location 契约（1-based line:col）; 文件级(空)→ 不猜行
        line1, col1 = parse_location(str(finding.location or ""))

        diagnostics.append(
            {
                "range": _finding_range(line1, col1, lines),
                "severity": sev_map.get(finding.severity, 3),
                "code": finding.rule_id,
                "source": "prompt-linter",
                "message": finding.description,
            }
        )

    return diagnostics


def _compute_score(text: str) -> dict[str, Any]:
    from ai_prompt_toolkit.linter.linter import PromptLinter

    linter = PromptLinter()
    result = linter.lint("realtime", text)
    return {
        "score": result.score,
        "total_rules": result.rule_count,
        "passed": result.passed_count,
        "failed": result.failed_count,
        "lint_time_ms": result.lint_time_ms,
    }


if _HAS_LSP:

    class PromptLanguageServer(LanguageServer):  # R332: [lsp] 钉 pygls 1.x(自带类型存根), 无需 type:ignore
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._debounce_timers: dict[str, asyncio.TimerHandle] = {}
            self._documents: dict[str, str] = {}

        def _schedule_lint(self, uri: str, text: str) -> None:
            loop = asyncio.get_event_loop()
            if uri in self._debounce_timers:
                self._debounce_timers[uri].cancel()
            self._debounce_timers[uri] = loop.call_later(
                _DEBOUNCE_MS / 1000.0, lambda: asyncio.ensure_future(self._do_lint(uri, text))
            )

        async def _do_lint(self, uri: str, text: str) -> None:
            try:
                diagnostics = _lint_to_diagnostics(text)
                self.publish_diagnostics(
                    uri,
                    [
                        lsp.Diagnostic(
                            range=lsp.Range(
                                start=lsp.Position(
                                    line=d["range"]["start"]["line"], character=d["range"]["start"]["character"]
                                ),
                                end=lsp.Position(
                                    line=d["range"]["end"]["line"], character=d["range"]["end"]["character"]
                                ),
                            ),
                            message=d["message"],
                            severity=lsp.DiagnosticSeverity(d["severity"]),
                            code=d["code"],
                            source=d["source"],
                        )
                        for d in diagnostics
                    ],
                )

                score = _compute_score(text)
                # R332: lsprotocol 2023 无 NOTIFICATION_CUSTOM 常量（旧 API 残留），自定义通知直接按
                # 方法名发；原写法在该常量缺失时对每次 lint 抛 AttributeError 被 except 吞掉=score 静默不发
                self.send_notification("prompt/score", score)
            except Exception as exc:  # best-effort lint 不崩 server；R332 静默→可见（降级不得静默）
                print(f"[prompt-lsp] lint 异常(不中断): {exc!r}", file=sys.stderr)

    server = PromptLanguageServer("prompt-lsp", "v1.0.0")

    @server.feature(lsp.TEXT_DOCUMENT_DID_OPEN)
    def did_open(params: lsp.DidOpenTextDocumentParams) -> None:
        uri = params.text_document.uri
        text = params.text_document.text
        server._documents[uri] = text
        server._schedule_lint(uri, text)

    @server.feature(lsp.TEXT_DOCUMENT_DID_CHANGE)
    def did_change(params: lsp.DidChangeTextDocumentParams) -> None:
        uri = params.text_document.uri
        text = ""
        for change in params.content_changes:
            text = change.text
        server._documents[uri] = text
        server._schedule_lint(uri, text)

    @server.feature(lsp.TEXT_DOCUMENT_DID_CLOSE)
    def did_close(params: lsp.DidCloseTextDocumentParams) -> None:
        uri = params.text_document.uri
        server._documents.pop(uri, None)
        if uri in server._debounce_timers:
            server._debounce_timers[uri].cancel()
            del server._debounce_timers[uri]
        server.publish_diagnostics(uri, [])

    @server.feature(lsp.TEXT_DOCUMENT_HOVER)
    def hover(params: lsp.HoverParams) -> lsp.Hover | None:
        from ai_prompt_toolkit.linter.fixer import AUTO_FIXABLE_RULES
        from ai_prompt_toolkit.linter.linter import CLI_AUTO_FIX_RULES
        from ai_prompt_toolkit.linter.rules import _RULE_MAP

        uri = params.text_document.uri
        text = server._documents.get(uri, "")
        if not text:
            return None
        diagnostics = _lint_to_diagnostics(text)
        line = params.position.line
        for d in diagnostics:
            if d["range"]["start"]["line"] == line:
                rule_id = d["code"]
                rule = _RULE_MAP.get(rule_id)
                if rule:
                    content = f"**{rule_id}: {rule.name}**\n\n{rule.description}\n\n修复: {rule.remediation}"
                    # R360-N2/F5: 语义区分——--fix 自动应用 53 集 vs 修复引擎 73 集
                    # (F5 前按声明 198 标 "--fix"=125 条无分派虚标, P3-41 落地)。
                    if rule_id in CLI_AUTO_FIX_RULES:
                        content += "\n\n⚡ 可自动修复(--fix)"
                    elif rule_id in AUTO_FIXABLE_RULES:
                        content += "\n\n⚡ 可自动修复(Quick Fix/修复引擎, --fix 默认不应用)"
                    return lsp.Hover(contents=lsp.MarkupContent(kind=lsp.MarkupKind.Markdown, value=content))
        return None

    @server.feature(lsp.TEXT_DOCUMENT_CODE_ACTION)
    def code_action(params: lsp.CodeActionParams) -> list[lsp.CodeAction] | None:
        from ai_prompt_toolkit.linter.fixer import AUTO_FIXABLE_RULES, Fixer
        from ai_prompt_toolkit.linter.rules import _RULE_MAP
        from ai_prompt_toolkit.types import Finding, Severity

        actions = []
        uri = params.text_document.uri
        doc_text = server._documents.get(uri, "")
        # 文档末尾 Position(含/不含尾部换行两态, 全文替换 edit 的 end 锚点)
        nl = doc_text.count("\n")
        if doc_text.endswith("\n"):
            doc_end = lsp.Position(line=nl, character=0)
        else:
            doc_end = lsp.Position(line=nl, character=len(doc_text) - doc_text.rfind("\n") - 1)
        for diag in params.context.diagnostics:
            rule_id = diag.code if isinstance(diag.code, str) else str(diag.code)
            rule = _RULE_MAP.get(rule_id)
            if rule and rule_id in AUTO_FIXABLE_RULES:
                # R360-N3: 附加 WorkspaceEdit(此前无 edit 无 command=LSP 原生
                # 客户端死按钮)。Fixer 引擎对单 finding 计算修复后文本, 全文替换
                # (确定性, rust-analyzer 同款标准做法); 修复无变化=不发 action
                # (空操作按钮=第二种死按钮, 不发)。
                fix_action = None
                if doc_text:
                    fixed = Fixer()._apply_fix(
                        Finding(rule_id=rule_id, severity=Severity.MEDIUM, description=""),
                        doc_text,
                    )
                    if fixed != doc_text:
                        fix_action = lsp.CodeAction(
                            title=f"修复 {rule_id}: {rule.name}",
                            kind=lsp.CodeActionKind.QuickFix,
                            diagnostics=[diag],
                            is_preferred=True,
                            edit=lsp.WorkspaceEdit(
                                changes={
                                    uri: [
                                        lsp.TextEdit(
                                            range=lsp.Range(
                                                start=lsp.Position(line=0, character=0),
                                                end=doc_end,
                                            ),
                                            new_text=fixed,
                                        )
                                    ]
                                }
                            ),
                        )
                if fix_action is not None:
                    actions.append(fix_action)
            if rule:
                actions.append(
                    lsp.CodeAction(
                        title=f"查看 {rule_id} 详情",
                        kind=lsp.CodeActionKind.QuickFix,
                        diagnostics=[diag],
                    )
                )
        return actions if actions else None


def create_lsp_server() -> Any:
    if not _HAS_LSP:
        hint = "LSP 功能需要 pygls 1.x：pip install 'ai-prompt-toolkit[lsp]'"
        if _LSP_IMPORT_ERROR:
            hint += f"（当前导入失败：{_LSP_IMPORT_ERROR}）"
        raise ImportError(hint)
    return server


def run_lsp_stdio() -> None:
    lsp_server = create_lsp_server()
    lsp_server.start_io()


def run_lsp_tcp(host: str = "127.0.0.1", port: int = 2087) -> None:
    lsp_server = create_lsp_server()
    lsp_server.start_tcp(host, port)
