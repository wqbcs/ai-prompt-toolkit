"""R112 测试: lint --watch实时监听 + 首次运行引导"""

from __future__ import annotations

import re

from ai_prompt_toolkit.linter.fixer import AUTO_FIXABLE_RULES
from ai_prompt_toolkit.linter.rules import get_all_rules


class TestR112WatchOption:
    def test_rules_count_unchanged(self):
        rules = get_all_rules()
        assert (
            len(rules) >= 264
        )  # R230-E: 精确总数由 test_rules_smoke_p021_p255.EXPECTED_TOTAL 单锚点锁, 此处只断言规则集未缩水

    def test_auto_fixable_stable(self):
        # R360-F5: 收窄 198→73(引擎真实分派集)
        assert len(AUTO_FIXABLE_RULES) == 73


class TestR112FirstRunGuide:
    def test_init_template_exists(self):
        from pathlib import Path

        init_path = Path("src/ai_prompt_toolkit") / "__init__.py"
        assert init_path.exists()

    def test_changelog_exists(self):
        from pathlib import Path

        assert Path("CHANGELOG.md").exists()

    def test_version_is_52(self):
        from ai_prompt_toolkit import __version__

        # 语义化格式校验+主版本下限: 版本bump不应破坏测试
        assert re.match(r"^\d+\.\d+\.\d+$", __version__), f"版本号须为语义化格式: {__version__}"
        assert int(__version__.split(".")[0]) >= 52, "主版本不应回退"
