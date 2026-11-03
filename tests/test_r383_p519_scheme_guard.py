"""R383 P5-19: B310 scheme 白名单 — 三处 urlopen 只允许 http(s)。

安全语义: 配置/环境提供的 endpoint 可能是 file:// 或自定义 scheme, 裸 urlopen
会读本地文件/触发意外协议; 白名单后统一安全失败(不发请求, 返回可诊断结果)。
"""

from __future__ import annotations

import urllib.request

import pytest

from ai_prompt_toolkit.notification import _post_json
from ai_prompt_toolkit.prompt_cache import LTSLogger
from ai_prompt_toolkit.tracing import HuaweiAOMConfig, HuaweiAOMExporter, Trace


@pytest.fixture
def no_urlopen(monkeypatch):
    calls: list[str] = []

    def _boom(req, *args, **kwargs):
        calls.append(str(req))
        raise AssertionError("urlopen must not be called for non-http(s) scheme")

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    return calls


def test_notification_rejects_file_scheme(no_urlopen):
    assert _post_json("file:///etc/passwd", {"msg": "x"}) is False
    assert no_urlopen == []


def test_notification_allows_https(monkeypatch):
    seen: list[str] = []

    class _Resp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _fake(req, timeout=None):
        seen.append(str(req))
        return _Resp()

    monkeypatch.setattr(urllib.request, "urlopen", _fake)
    assert _post_json("https://example.com/hook", {"msg": "x"}) is True
    assert seen


def test_lts_logger_rejects_file_scheme(no_urlopen):
    logger = LTSLogger(group_id="g", stream_id="s", endpoint="file:///tmp/lts", enabled=True)
    logger.log("INFO", "hello")
    assert logger.flush() == 0
    assert no_urlopen == []


def test_aom_exporter_rejects_file_scheme(no_urlopen):
    exporter = HuaweiAOMExporter(HuaweiAOMConfig(endpoint="file:///tmp/aom", project_id="p", ak="a", sk="s"))
    trace = Trace(trace_id="t-1", name="demo")
    result = exporter.export_trace(trace)
    assert result["status"] == "export_failed"
    assert "scheme" in result["error"]
    assert no_urlopen == []
