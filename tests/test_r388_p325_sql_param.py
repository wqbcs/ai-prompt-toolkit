"""P3-25: eval_store.get_trace_stats SQL 参数化（bandit B608 唯一真发现）。

R341 深测轮分诊：get_trace_stats `WHERE operation='{operation}'` f-string
插值是全仓唯一 B608 真发现（其余 B608 面均白名单/占位符形态误报已定性）。
调用方=内部/测试面（无用户输入面，低风险非安全漏洞）——加固形态=参数化，
行为契约（返回 dict 四键 + 异常兜底零值 dict）不变。

红绿演示：注入形态 operation（含 `' OR '1'='1`）在旧实现下命中全表统计
（拼接进 WHERE 子句），参数化后按字面等值匹配 → count=0。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from ai_prompt_toolkit.eval_store import EvalStore

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture()
def store_with_traces(tmp_path: Path) -> EvalStore:
    store = EvalStore(tmp_path / "stats.db")
    store.record_trace("snap-1", "lint", latency_ms=10, token_count=100, cost=0.01)
    store.record_trace("snap-2", "lint", latency_ms=30, token_count=300, cost=0.03)
    store.record_trace("snap-3", "scan", latency_ms=20, token_count=200, cost=0.02)
    yield store
    store.close()


class TestTraceStatsParameterized:
    def test_no_filter_totals(self, store_with_traces: EvalStore) -> None:
        stats = store_with_traces.get_trace_stats()
        assert stats["count"] == 3
        assert stats["total_tokens"] == 600

    def test_operation_filter_exact_match(self, store_with_traces: EvalStore) -> None:
        stats = store_with_traces.get_trace_stats("lint")
        assert stats["count"] == 2
        assert stats["total_tokens"] == 400
        assert stats["avg_latency_ms"] == 20.0

    def test_injection_payload_treated_as_literal(self, store_with_traces: EvalStore) -> None:
        """参数化核心验收：SQL 元字符按字面值匹配，不扩为全表统计。"""
        payload = "x' OR '1'='1"
        stats = store_with_traces.get_trace_stats(payload)
        assert stats["count"] == 0
        assert stats["total_tokens"] == 0

    def test_contract_keys_stable(self, store_with_traces: EvalStore) -> None:
        stats = store_with_traces.get_trace_stats("scan")
        assert set(stats) == {"count", "avg_latency_ms", "total_tokens", "total_cost"}
        assert stats["count"] == 1
