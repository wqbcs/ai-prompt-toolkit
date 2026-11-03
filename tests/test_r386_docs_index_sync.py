"""R386: MkDocs 站点首页数字纳入 sync_readme_metrics 护栏

根因: 三语 README 的测试数/版本由 gate 自动同步并校验, 但 docs/index.md
(站点首页) 不在覆盖面 —— P3-17 R385 抽查抓到首页仍写 7341 tests / v67.34.154。
本文件守护:
1. 真值一致: 首页测试数/版本 == sync_readme_metrics._facts() 同一真源
2. 漂移可检出: 伪造旧数字必须产出具体 issue(否则护栏失效)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import sync_readme_metrics as srm  # noqa: E402


def test_docs_index_matches_real_facts():
    """首页数字必须与 README/徽章同真源; 升版或加测试轮未同步首页 → 红。"""
    facts = srm._facts()
    assert srm._docs_index_issues(facts) == []


def test_docs_index_drift_detected():
    """旧数字必须被检出(测试数/版本各一条)。"""
    issues = srm._docs_index_issues({"tests": 7341, "version": "67.34.154"})
    assert len(issues) == 2
    assert "docs/index/测试数" in issues[0]
    assert "docs/index/版本" in issues[1]
    assert "7341" in issues[0] and "67.34.154" in issues[1]
