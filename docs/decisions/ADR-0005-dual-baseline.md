# ADR-0005：双基线棘轮——误报与漏检分开度量、只收紧不放松

- 状态：已采纳
- 日期：2026-11-03
- 关联：[规则误报率基线](../reference/规则误报率基线.md) · [规则漏检率基线](../reference/规则漏检率基线.md) · [known_misses](../reference/known_misses.md)

## 背景

检测器可信度的最大失败模式不是"一开始就不灵"，而是**悄悄失灵**（silent degradation）。
单一"准确率"数字既掩盖误报，也掩盖漏检；只报好消息的基线不可审计。

## 决策

1. **两个独立基线**：误报面=60 条干净 prompt（当前 0.81%，固定样本、逐条可复现）；
   漏检面=708 条 golden 攻击探针（当前 0.00%，期望命中单元 394）；
2. **样本随包分发**：`prompt-cli baseline` 在任意机器一条命令复现两列数字；
3. **棘轮纪律**：曲线/数字只允许收紧（误报率不得回升；漏检新增需补探针或进台账）；
4. **外部独立面如实公开**：PIGuard NotInject 339 条 hard-benign 误杀率、deepset
   holdout 的已知漏检台账（`docs/reference/known_misses.md`）一并公开，不事后调参已公开的
   独立 holdout 结果叙事。

## 后果

正面：可信度可被外部机器验证；每次发版自动重生成历史曲线（`baseline_history.jsonl`）。
代价：每轮改动都要跑双基线；收紧空间越来越小，后期只能靠新样本面扩张。

## 被否方案

| 方案 | 否决理由 |
|---|---|
| 宣称"零误报/零漏检" | 不可证伪的营销话术；泄漏一条即失去全部可信度 |
| 只公开误报率 | 漏检是更危险的面（放过攻击），不公开等于隐藏风险 |
| 单一综合分（F1） | 掩盖两个方向的独立恶化，无法指导修复 |

## 机器护栏

- `tests/test_r329_readme_mirror_drift.py` 等 README 数字镜像测试（公开数字=代码真值）
- `scripts/release_gate.py` 双基线步骤 + `badges/baseline-trend.svg` 确定性重生成
- `docs/overdefense_history.jsonl` 过防御时间序列（只收紧）
