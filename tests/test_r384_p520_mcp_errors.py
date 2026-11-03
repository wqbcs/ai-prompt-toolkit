"""R384 P5-20: MCP 参数错误面 -32602 化 + fuzz 脚本人话化。

验收对应 02 板 P5-20：缺参/非法参数形态 → JSON-RPC -32602（InvalidParams），
不再落 -32603 + 裸 Python 异常文本；atheris 缺失 → 人话指引 + rc≠0（无 Traceback）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _call(tool_name: str, arguments: object) -> dict:
    from ai_prompt_toolkit.mcp_server import _handle_tool_call

    data = json.loads(_handle_tool_call(1, {"name": tool_name, "arguments": arguments}))
    assert data["jsonrpc"] == "2.0"
    return data


def test_missing_required_argument_is_invalid_params(monkeypatch):
    monkeypatch.delenv("PROMPT_MCP_API_KEY", raising=False)
    resp = _call("prompt_lint", {})
    assert "result" not in resp
    assert resp["error"]["code"] == -32602
    msg = resp["error"]["message"]
    assert "file_path" in msg
    assert "KeyError" not in msg
    assert "Traceback" not in msg


def test_non_object_arguments_is_invalid_params(monkeypatch):
    monkeypatch.delenv("PROMPT_MCP_API_KEY", raising=False)
    resp = _call("prompt_lint", ["not-an-object"])
    assert resp["error"]["code"] == -32602
    assert "must be an object" in resp["error"]["message"]


def test_handler_type_error_falls_back_to_invalid_params(monkeypatch):
    monkeypatch.delenv("PROMPT_MCP_API_KEY", raising=False)
    resp = _call("prompt_lint", {"file_path": 123})
    assert resp["error"]["code"] == -32602
    assert "Invalid params" in resp["error"]["message"]


def test_required_args_are_derived_from_tool_schema(monkeypatch):
    from ai_prompt_toolkit.mcp_server import _tool_required_args

    monkeypatch.delenv("PROMPT_MCP_API_KEY", raising=False)
    required = _tool_required_args()
    assert required["prompt_lint"] == ("file_path",)
    assert required["prompt_scan"] == ("file_path",)
    assert all(isinstance(v, tuple) for v in required.values())


def test_fuzz_script_without_atheris_is_humanized():
    env = os.environ.copy()
    env.pop("PROMPT_MCP_API_KEY", None)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "fuzz_lint.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=120,
    )
    assert proc.returncode == 2
    assert "未安装 atheris" in proc.stderr
    assert "Traceback" not in proc.stderr
