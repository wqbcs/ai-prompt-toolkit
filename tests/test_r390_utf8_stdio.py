"""R390: UTF-8 stdio 引导回归测试 — Windows 管道编码契约。

背景: Windows 上 stdout 接管道时 Python 默认用 locale 编码(cp936), 而
stdio 协议/测试/CI 一律按 UTF-8 解码 — 中文响应写出 0xb6 即触发
UnicodeDecodeError。修复面 = cli_entry 先 reconfigure 再进 click。

覆盖:
1. GBK 流被 reconfigure 成 UTF-8(stdin/stdout/stderr 全覆盖)
2. 已 UTF-8 流零动作(幂等, 不重复包裹)
3. 无 reconfigure 的假流(StringIO)安全跳过
4. reconfigure 抛异常被吞掉(编码修正不得成为启动失败点)
5. 真子进程: `python -m ai_prompt_toolkit --version` 字节流可按 UTF-8 解码
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
from typing import TYPE_CHECKING

from ai_prompt_toolkit.cli_core import _ensure_utf8_stdio

if TYPE_CHECKING:
    import pytest


class _FakeStream:
    """最小可观察流: 记录 reconfigure 调用参数。"""

    def __init__(self, encoding: str, *, fail: bool = False) -> None:
        self.encoding = encoding
        self.calls: list[dict[str, str]] = []
        self._fail = fail

    def reconfigure(self, **kwargs: str) -> None:
        if self._fail:
            raise OSError("reconfigure not supported here")
        self.calls.append(kwargs)
        self.encoding = kwargs.get("encoding", self.encoding)


def _patch_streams(monkeypatch: pytest.MonkeyPatch, stdout: object, stderr: object, stdin: object) -> None:
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)
    monkeypatch.setattr(sys, "stdin", stdin)


def test_gbk_streams_reconfigured_to_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _FakeStream("cp936")
    err = _FakeStream("gbk")
    inp = _FakeStream("cp936")
    _patch_streams(monkeypatch, out, err, inp)

    _ensure_utf8_stdio()

    for stream in (out, err, inp):
        assert stream.calls == [{"encoding": "utf-8", "errors": "replace"}]
        assert stream.encoding == "utf-8"


def test_already_utf8_stream_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _FakeStream("utf-8")
    err = _FakeStream("UTF_8")
    inp = _FakeStream("utf8")
    _patch_streams(monkeypatch, out, err, inp)

    _ensure_utf8_stdio()

    assert out.calls == []
    assert err.calls == []
    assert inp.calls == []


def test_streams_without_reconfigure_are_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_streams(monkeypatch, io.StringIO(), io.StringIO(), io.StringIO())

    _ensure_utf8_stdio()  # 不抛异常即通过


def test_reconfigure_failure_is_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    out = _FakeStream("cp936", fail=True)
    err = _FakeStream("cp936", fail=True)
    inp = _FakeStream("cp936", fail=True)
    _patch_streams(monkeypatch, out, err, inp)

    _ensure_utf8_stdio()  # 编码修正失败不得阻止 CLI 启动

    assert out.calls == []


def test_none_streams_are_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_streams(monkeypatch, None, None, None)  # type: ignore[arg-type]

    _ensure_utf8_stdio()


def test_subprocess_version_output_is_utf8() -> None:
    """真子进程: 输出字节必须能严格按 UTF-8 解码(Windows cp936 回归)。"""
    env = dict(os.environ)
    env.pop("PYTHONIOENCODING", None)
    env.pop("PYTHONUTF8", None)
    proc = subprocess.run(
        [sys.executable, "-m", "ai_prompt_toolkit", "--version"],
        capture_output=True,
        env=env,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    text = proc.stdout.decode("utf-8")  # 严格解码: 非 UTF-8 即失败
    assert "prompt-cli" in text
    assert "组件统计" in text
