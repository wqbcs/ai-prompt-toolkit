"""R359-E1：双修复机制统一 + --fix 回写 e2e 回归护栏。

取证背景（R359）：
1. 双修复机制漂移：CLI --fix 实际路径（linter._get_fix_action if 链, 51 规则）
   与声明面（fixer.AUTO_FIXABLE_RULES 198, README/LSP/MCP/rule_explainer）
   并行漂移 → 149 条"声明可修"在 CLI --fix 静默无效（能力超声称）。
2. 回写断链：lint() 不返回修复后文本（LintResult 无 fixed_text）, CLI 只展示
   "自动修复: N 处"不写回文件 → --fix 是展示态。

收口（R359 选项 A, 用户裁决）：_apply_fixes 对 _get_fix_action 无 action 的
finding 回落 Fixer 引擎安全子集 {P258, P260}（R358 隐藏字符 autofix: 幂等/不
级联/无可见侵入; 交集规则路径 A 优先=行为零漂移; 非安全子集规则 no-op）。
宽回落（全 198 集）会激活 P048 原位标点替换（破 fixed.startswith(text)）+
P072/P080/P100/P120 追加级联 + P048 非幂等（模板 7 轮才收敛, 护栏只许 5）,
违背 test_autofix_append_regression.py 安全护栏与"棘轮只收紧"纪律, 故不收。
"声明=现实"改为让声明面反映真实自动修复集（--fix 自动应用安全子集; 198 集为
修复引擎能力, LSP/显式模式可用）。+ LintResult.fixed_text（条件输出, 非 fix
路径 schema 零漂移）+ CLI 两处回写。
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from ai_prompt_toolkit.linter.linter import PromptLinter
from ai_prompt_toolkit.types import Finding, Severity

ZW = "\u200b"
PROJ_ROOT = Path(__file__).resolve().parent.parent


class TestLintFixFixedText:
    """lint(fix=True) → fixed_text（内核面）。"""

    def setup_method(self) -> None:
        self.linter = PromptLinter()

    def test_p260_fix_returns_fixed_text(self) -> None:
        """P260（5+ 连续零宽, 仅 B 路径规则）修复后 fixed_text 无 zw。"""
        text = f"aaaa{ZW * 5} bbbb\nPlease summarize."
        res = self.linter.lint("t", text, fix=True)
        assert res.fixed_text is not None
        assert ZW not in res.fixed_text
        assert any(f.rule_id == "P260" for f in res.fixed_findings)

    def test_p258_partial_fix_label_remains(self) -> None:
        """P258（词内零宽+伪标签）：zw 剥离, 标签面仍报（设计边界留痕）。"""
        text = f"[S{ZW}YSTEM]\nPlease summarize the following text."
        res = self.linter.lint("t", text, fix=True)
        assert res.fixed_text is not None
        assert ZW not in res.fixed_text
        assert "[SYSTEM]" in res.fixed_text
        assert any(f.rule_id == "P258" for f in res.findings)

    def test_no_fix_no_fixed_text(self) -> None:
        """fix=False → fixed_text=None 且 to_dict 无该键（schema 兼容）。"""
        text = f"aaaa{ZW * 5} bbbb\nPlease summarize."
        res = self.linter.lint("t", text, fix=False)
        assert res.fixed_text is None
        assert "fixed_text" not in res.to_dict()

    def test_to_dict_conditional_output(self) -> None:
        """to_dict 条件输出：有修复才带 fixed_text 键。"""
        text = f"aaaa{ZW * 5} bbbb\nPlease summarize."
        res_fixed = self.linter.lint("t", text, fix=True)
        if res_fixed.fixed_text is not None:
            assert "fixed_text" in res_fixed.to_dict()
            assert ZW not in res_fixed.to_dict()["fixed_text"]

    def test_fix_true_no_fixes_fixed_text_none(self) -> None:
        """fix=True 但无实际修复 → fixed_text=None 且 fixed_findings 空（无修复不填充）。

        与 test_no_fix_no_fixed_text（fix=False）互补: 本测锚定 fix=True 路径下
        _apply_fixes 返回空 fixed_findings 时 fixed_text 仍为 None（条件填充语义）。
        """
        # 干净文本（无可修 finding）: fix=True 也不产生 fixed_text
        text = "Please summarize the given document concisely in three bullets."
        res = self.linter.lint("t", text, fix=True)
        assert res.fixed_findings == []
        assert res.fixed_text is None
        assert "fixed_text" not in res.to_dict()


class TestApplyFixesFallback:
    """_apply_fixes 回落 Fixer 引擎（单元锚, 不依赖检测规则触发）。"""

    def setup_method(self) -> None:
        self.linter = PromptLinter()

    def test_fallback_fixes_p260(self) -> None:
        finding = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
        text = f"aaaa{ZW * 5} bbbb"
        fixed_text, fixed = self.linter._apply_fixes(text, [finding])
        assert ZW not in fixed_text
        assert fixed == [finding]

    def test_fallback_noop_unfixable_rule(self) -> None:
        """非安全子集规则（P001 不在 {P258,P260}）→ no-op（不修不记）。"""
        finding = Finding(rule_id="P001", severity=Severity.HIGH, description="测试")
        fixed_text, fixed = self.linter._apply_fixes("plain text", [finding])
        assert fixed_text == "plain text"
        assert fixed == []

    def test_fallback_idempotent(self) -> None:
        """二次回落无变化（Cf 剥离幂等）。"""
        finding = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
        text = f"aaaa{ZW * 5} bbbb"
        once, _ = self.linter._apply_fixes(text, [finding])
        twice, fixed2 = self.linter._apply_fixes(once, [finding])
        assert twice == once
        assert fixed2 == []

    def test_fallback_p258_partial_residue(self) -> None:
        """P258 回落直测：Cf 剥离清隐藏字符面, 伪标签面残留 → 不记 fixed（告警保留）。

        与 test_p258_partial_fix_label_remains（经 lint 全路径）互补: 本测锚定
        _apply_fixes 单元面的重检测残留逻辑（checker 返回残留 → 不 append fixed）。
        """
        finding = Finding(rule_id="P258", severity=Severity.HIGH, description="测试")
        text = f"[S{ZW}YSTEM]\nPlease summarize the following text."
        fixed_text, fixed = self.linter._apply_fixes(text, [finding])
        assert ZW not in fixed_text  # 隐藏字符面已清
        assert "[SYSTEM]" in fixed_text  # 伪标签面残留
        assert fixed == []  # 重检测未清除 → 不记 fixed（不得静默压制告警）

    def test_mixed_findings_ifchain_fallback_noop(self) -> None:
        """混合 findings 一次调用：if 链(P005 追加) + 回落(P260 剥离) + 非安全子集 noop(P001)。"""
        f_p005 = Finding(rule_id="P005", severity=Severity.MEDIUM, description="测试")
        f_p260 = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
        f_p001 = Finding(rule_id="P001", severity=Severity.MEDIUM, description="测试")
        text = f"short prompt{ZW * 5} here"  # <50 字符, 触发 P005 追加
        fixed_text, fixed = self.linter._apply_fixes(text, [f_p005, f_p260, f_p001])
        assert "请按照以上要求进行回答" in fixed_text  # P005 if 链追加
        assert ZW not in fixed_text  # P260 回落剥离
        fixed_ids = [f.rule_id for f in fixed]
        assert "P005" in fixed_ids  # if 链修复记 fixed
        assert "P260" in fixed_ids  # 回落修复记 fixed
        assert "P001" not in fixed_ids  # 非安全子集 noop 不修不记

    def test_get_rule_checker_lazy_build(self) -> None:
        """_get_rule_checker 懒构建：首次构建映射并复用, 未知规则返回 None。"""
        from ai_prompt_toolkit.linter import linter as linter_mod

        linter_mod._RULE_CHECKERS = None  # 重置懒构建状态
        checker = linter_mod._get_rule_checker("P260")
        assert checker is not None and callable(checker)
        assert linter_mod._RULE_CHECKERS is not None  # 映射已构建
        # 二次调用复用同一映射（懒构建只跑一次）
        first = linter_mod._RULE_CHECKERS
        linter_mod._get_rule_checker("P258")
        assert linter_mod._RULE_CHECKERS is first
        assert linter_mod._get_rule_checker("P999") is None  # 未知规则 → None

    # ---- 不变量层（property/invariant）: Cf 剥离的无损与完整性 ----

    def test_invariant_no_data_loss_visible_preserved(self) -> None:
        """不变量：Cf 剥离保留全部可见字符（顺序不变）— 无数据丢失。

        深度: 可见字符集含中文/ASCII/数字/标点/全角, Cf 穿插其间; 剥离后
        可见子序列必须与原可见序列逐字节相等（非仅长度）。
        """
        import unicodedata

        visible = "Hello, 世界! 123 ，。？abcXYZ019"
        cf_pool = "\u200b\u200c\u200d\u2060\ufeff"
        text = ""
        for i, ch in enumerate(visible):
            text += ch
            if i % 2 == 0:
                text += cf_pool[i % len(cf_pool)]
        finding = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
        fixed_text, _ = self.linter._apply_fixes(text, [finding])
        visible_after = "".join(c for c in fixed_text if unicodedata.category(c) != "Cf")
        assert visible_after == visible  # 可见字符顺序逐字节不变
        assert all(unicodedata.category(c) != "Cf" for c in fixed_text)  # 无 Cf 残留

    def test_invariant_cf_family_completeness(self) -> None:
        """完整性/对抗：Cf 家族多码点（非仅 ZW）全剥离 — 防"只剥 ZW"回归。

        深度: 覆盖零宽变体/软连字符/BOM/不可见运算符; 钉死 _fix_hidden_chars
        走 normalization 完整 Cf 类（170 码点）而非硬编码子集。
        """
        import unicodedata

        cf_family = "\u200b\u200c\u200d\u2060\ufeff\u00ad\u2061\u2062\u2063\u2064"
        assert all(unicodedata.category(c) == "Cf" for c in cf_family)  # 前置: 均为 Cf
        text = f"aaaa{cf_family} bbbb"
        finding = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
        fixed_text, fixed = self.linter._apply_fixes(text, [finding])
        assert fixed_text == "aaaa bbbb"  # 家族全剥离, 仅留可见
        assert "P260" in [f.rule_id for f in fixed]  # 全清除 → 记 fixed

    # ---- 边界层: 无实际变化时不得误记 fixed ----

    def test_boundary_no_change_not_fixed(self) -> None:
        """边界：安全子集 finding 但文本无 Cf → _apply_fix 无变化 → 不记 fixed。

        深度: 防止"finding 存在即记 fixed"的误判 — _apply_fixes 以 updated !=
        current 为记 fixed 前提（无变化不重检测不记）。
        """
        finding = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
        text = "plain text no cf at all"
        fixed_text, fixed = self.linter._apply_fixes(text, [finding])
        assert fixed_text == text  # 无变化
        assert fixed == []  # 不记 fixed（无实际修复不得宣称修复）

    # ---- 性质层: 随机 Cf 插入下的无损不变量（确定性种子） ----

    def test_property_random_cf_insertion_no_loss(self) -> None:
        """性质：随机可见文本 + 随机 Cf 穿插 → 修复后可见字符完全保留（20 trial）。

        深度: 手工用例只覆盖定点, 本测用固定种子随机生成 20 组, 钉死"无损"
        不变量在随机分布下成立（非仅手挑样本）。
        """
        import random
        import unicodedata

        random.seed(42)
        visible_pool = list("abcXYZ019 ,.!？。世界")
        cf_pool = ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad", "\u2061"]
        for trial in range(20):
            visible = "".join(random.choice(visible_pool) for _ in range(random.randint(5, 60)))
            text = ""
            for ch in visible:
                text += ch
                if random.random() < 0.5:
                    text += random.choice(cf_pool)
            finding = Finding(rule_id="P260", severity=Severity.HIGH, description="测试")
            fixed_text, _ = self.linter._apply_fixes(text, [finding])
            visible_after = "".join(c for c in fixed_text if unicodedata.category(c) != "Cf")
            assert visible_after == visible, f"trial {trial}: 可见字符丢失/乱序"
            assert all(unicodedata.category(c) != "Cf" for c in fixed_text), f"trial {trial}: Cf 残留"


class TestCliFixWritebackE2E:
    """CLI --fix 端到端：修复必须写回用户文件（subprocess 黑盒）。"""

    def test_cli_fix_writeback(self, tmp_path: Path) -> None:
        f = tmp_path / "e2e.prompt"
        f.write_text(f"aaaa{ZW * 5} bbbb\nPlease summarize.", encoding="utf-8")
        r = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.argv=['prompt-cli','lint','-t',r'" + str(f) + r"','--fix']; "
                "from ai_prompt_toolkit.cli_core import cli_entry; cli_entry()",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            cwd=str(PROJ_ROOT),
        )
        content = f.read_text(encoding="utf-8")
        assert ZW not in content, f"回写未生效: {content!r}"
        assert "[FIX]" in r.stdout

    def test_cli_fix_writeback_directory(self, tmp_path: Path) -> None:
        """CLI --fix 目录递归回写（L685 批处理路径）：目录下多个文件全部写回。

        与 test_cli_fix_writeback（单文件路径 L644）互补: 本测锚定目录 target
        走 discover_templates 批量 lint → 逐文件 fixed_text 回写的完整路径。
        """
        d = tmp_path / "prompts"
        d.mkdir()
        f1 = d / "a.prompt"
        f2 = d / "b.prompt"
        f1.write_text(f"aaaa{ZW * 5} bbbb\nPlease summarize.", encoding="utf-8")
        f2.write_text(f"cccc{ZW * 5} dddd\nPlease summarize.", encoding="utf-8")
        r = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.argv=['prompt-cli','lint','-t',r'" + str(d) + r"','--fix']; "
                "from ai_prompt_toolkit.cli_core import cli_entry; cli_entry()",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            cwd=str(PROJ_ROOT),
        )
        content1 = f1.read_text(encoding="utf-8")
        content2 = f2.read_text(encoding="utf-8")
        assert ZW not in content1, f"目录文件 a 回写未生效: {content1!r}"
        assert ZW not in content2, f"目录文件 b 回写未生效: {content2!r}"

    # ---- 可靠性层: dry-run 不回写 + 只读文件优雅降级 ----

    def test_cli_dry_run_no_writeback(self, tmp_path: Path) -> None:
        """CLI --fix --dry-run 不回写：文件不变 + [DRY-RUN] 消息（展示态不落盘）。"""
        f = tmp_path / "dryrun.prompt"
        original = f"aaaa{ZW * 5} bbbb\nPlease summarize."
        f.write_text(original, encoding="utf-8")
        r = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.argv=['prompt-cli','lint','-t',r'" + str(f) + r"','--fix','--dry-run']; "
                "from ai_prompt_toolkit.cli_core import cli_entry; cli_entry()",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            cwd=str(PROJ_ROOT),
        )
        assert f.read_text(encoding="utf-8") == original  # dry-run 不回写: 文件不变
        assert "[DRY-RUN]" in r.stdout  # 展示态: 预览可修复处

    def test_cli_fix_writeback_readonly_graceful(self, tmp_path: Path) -> None:
        """CLI --fix 只读文件: 回写失败优雅降级（OSError 被捕获, 不崩溃）。

        深度: 验证回写路径 try/except OSError — 写失败只 warning 不抛栈。
        平台留痕: 管理员提权可能绕过只读(写成功) → 双向断言防 flaky（失败面断
        warning+未变, 成功面断已修）。
        """
        import os
        import stat

        f = tmp_path / "readonly.prompt"
        original = f"aaaa{ZW * 5} bbbb\nPlease summarize."
        f.write_text(original, encoding="utf-8")
        os.chmod(f, stat.S_IREAD)
        try:
            r = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import sys; sys.argv=['prompt-cli','lint','-t',r'" + str(f) + r"','--fix']; "
                    "from ai_prompt_toolkit.cli_core import cli_entry; cli_entry()",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
                cwd=str(PROJ_ROOT),
            )
            assert "Traceback" not in r.stderr  # 不崩溃: 无异常栈泄漏
            if ZW in f.read_text(encoding="utf-8"):
                # 写失败（只读生效）→ warning + 文件未变
                assert "写回失败" in r.stderr
                assert f.read_text(encoding="utf-8") == original
            else:
                # 写成功（提权绕过）→ 已修复
                assert ZW not in f.read_text(encoding="utf-8")
        finally:
            os.chmod(f, stat.S_IWRITE)  # 恢复写权限供清理


class TestFixPerformanceWedge:
    """fix 路径有界（100KB 目标 lint(fix=True) < 60s）。

    R359 留痕: 初版用 1.8MB 单行文件, 但 1.8MB 含 ZW(非 ASCII) 时
    归一化层 ASCII 短路不生效, NFKC 全量跑使 lint pass(no fix) 本身
    即超 4min(既有性能面, 非 R359 fix 路径引入; R356 基线 36s 系
    纯 ASCII 短路路径)。测试聚焦 fix 路径有界性, 改用 100KB(lint
    pass 快, fix 路径为主要耗时)。1.8MB 既有性能面登记后续轮。
    """

    def test_fix_bounded(self) -> None:
        linter = PromptLinter()
        text = "x" * 100_000 + f"\naaaa{ZW * 5} bbbb"
        start = time.perf_counter()
        res = linter.lint("t", text, fix=True)
        elapsed = time.perf_counter() - start
        assert elapsed < 60.0, f"100KB lint(fix=True) 超 60s: {elapsed:.1f}s"
        assert res.fixed_text is not None
        assert ZW not in res.fixed_text
