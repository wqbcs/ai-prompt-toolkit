"""R390: 跨平台 stdio UTF-8 契约 — CLI / 协议 server 共用的单一真源。

根因: Windows 上 Python 接管道/重定向时默认使用 locale 编码(cp936/GBK),
而 stdio 协议(行 JSON)、MCP JSON-RPC、CI 日志消费端一律按 UTF-8 解码 —
中文/符号(✗/⚠)写出即触发 UnicodeDecodeError/UnicodeEncodeError。

纪律:
- 仅对支持 ``reconfigure`` 的文本流生效(StringIO/CliRunner 假流跳过)
- 已是 UTF-8 时零动作(幂等)
- 任何异常吞掉 — 编码修正绝不能成为新的启动失败点
- 只依赖 stdlib, 可被 cli_core / mcp_server / 脚本安全复用
"""

from __future__ import annotations

import sys


def ensure_utf8_stdio() -> None:
    """把 stdin/stdout/stderr 统一为 UTF-8(支持者生效, 失败静默)。"""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is None:  # pythonw 下 std 流可能为 None
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        encoding = (getattr(stream, "encoding", "") or "").lower().replace("-", "").replace("_", "")
        if encoding == "utf8":
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            continue
