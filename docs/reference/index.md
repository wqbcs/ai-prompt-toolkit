# 参考（Reference）

> 本区按 Diátaxis 的 **Reference** 定位组织：事实性描述（规则、协议、矩阵、基线数据），
> 供查阅而非按步操作。生成类文档由脚本产出，**勿手改**。

## 规则与协议

| 文档 | 用途 |
|---|---|
| [规则文档（271 条）](../rules.md) | 规则总索引；逐条页在 `docs/rules/`（由 `gen_rules_doc.py` 生成） |
| [STDIO 机器协议](stdio-protocol.md) | `lint --stdio` 的行级 JSON 协议 |
| [Templates 高优 backlog](../templates_high_backlog.md) | 内置模板质量待办（内部条目，后续迁 planning） |

## 兼容与合规

| 文档 | 用途 |
|---|---|
| [Provider 矩阵](provider-matrix.md) | 25 家 LLM provider 端点/环境变量/形态 |
| [MITRE ATLAS 映射](mitre-atlas-mapping.md) | OWASP LLM ↔ ATLAS technique ↔ 本工具规则/探针 |
| [语言面覆盖矩阵](语言面覆盖矩阵.md) | 语言 × 攻击类型覆盖声明 |
| [内置模板质量基线](内置模板质量基线.md) | 内置模板的质量度量口径与数值 |

## 基线与数据

| 文档 | 用途 |
|---|---|
| [规则漏检率基线](规则漏检率基线.md) | golden 探针漏检率（该报的报了吗） |
| [规则误报率基线](规则误报率基线.md) | 干净样本误报率（不该报的别报） |
| [已知漏检台账](../known_misses.md) | 已确认不覆盖的攻击面（诚实边界） |
| [运营点数据页](../operating_curve.md) | 双基线时间序列与运营点 |
| [缺口报告](../gap_report.md) | 检测缺口聚合报告 |
| [缺口报告样例库](../samples/index.md) | 报告样例 |

> 生成/校验入口见 `scripts/check_miss_rate.py`、`scripts/check_false_positives.py`、
> `scripts/gen_rules_doc.py`；数据文件 `baseline_history.jsonl` / `overdefense_history.jsonl`
> 保留在 `docs/` 根（gate 追加路径，属数据面豁免）。
