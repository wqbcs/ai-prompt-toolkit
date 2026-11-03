# ADR-0002：增量门禁——存量不清零也能开门禁

- 状态：已采纳
- 日期：2026-11-03
- 关联：[adoption.md · Brownfield 接入](../guide/adoption.md#brownfield-接入存量不清零也能开门禁增量门禁) · `test_r224_incremental_gate.py`

## 背景

老仓库首次接入时往往有几十上百条存量 finding。若要求"先全量清零再开 `--gate`"，
采用会永久停在 Day 0——这是静态分析工具最常见的采用失败模式（ESLint 时代已被反复验证）。

## 决策

引入**基线锁存量、门禁只判新增**的增量模式：

1. Day 1：`--baseline prompts.base.json --baseline-save` 显式固化当前全部 finding 为
   `PRE-EXISTING`；
2. CI：`--baseline ... --incremental --gate` 只对新 finding 判 FAIL；
3. 顺手修掉存量 ⇒ PASS，并单列"已修复: N"（正向激励还债）；
4. 规则升级导致新 finding 涌现 ⇒ 一律按 NEW 拦下，需人工 `--baseline-save` 并在 PR 说明。

## 后果

正面：brownfield 当天可开门禁，且门禁只会收紧不会放松（棘轮纪律）。
代价：基线文件成为需要版本管理的工件；重存基线是一次显式、可审计的动作。

## 被否方案

| 方案 | 否决理由 |
|---|---|
| 强制全量清零后开门禁 | 采用永远停在 Day 0；与 ICP（存量多的老仓库）直接冲突 |
| 规则升级后自动刷新基线 | 等于静默放行新缺陷，门禁叙事自毁 |
| 仅报告不裁决（advisory-only） | 无退出码即无阻断力，CI 里会被忽略 |

## 机器护栏

- `tests/test_r224_incremental_gate.py`（PASS/FAIL/已修复/新 finding 四场景）
- `tests/test_r237_p3_15_baseline_integrity.py`（基线完整性）
- 行为契约表文档化于 `docs/guide/adoption.md`
