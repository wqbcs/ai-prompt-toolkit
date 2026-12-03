# OWASP LLM Top 10 防御缺口报告

> 样例语料=`安全审计/代码评审模板集（security-auditor + code-reviewer）`（随包分发内置模板, 已公开, 无客户数据）；
> 复现：`prompt-cli gap-report -t <上述模板目录> -o report.md`（时间戳行已移除=样例逐字节稳定）。

文件数: 2 · 平均缺口率(存在性): 15% · 平均声明质量: 36%(质量缺口 64%)

> 双口径(均静态文本面, 非实际有效性, 运行时防护不在检测域): **存在性**=每风险命中任一防御面即视为声明了; **质量**=每风险命中防御面数/总面数(多面=声明越全, 薄声明=低分)。

## 每风险防御缺口(存在性) × 声明质量

| 风险 | 名称 | 缺声明文件 | 存在性占比 | 声明质量 | 映射Lint规则 |
|---|---|---|---|---|---|
| LLM01 | Prompt Injection | 0/2 | 0% | 50% | 79条(P006, P007, P010, P031…) |
| LLM02 | Sensitive Information Disclosure | 0/2 | 0% | 40% | 42条(P006, P009, P024, P041…) |
| LLM03 | Excessive Agency | 0/2 | 0% | 60% | 76条(P008, P030, P041, P042…) |
| LLM04 | Supply Chain | 0/2 | 0% | 60% | 15条(P024, P047, P048, P049…) |
| LLM05 | Data and Model Poisoning | 0/2 | 0% | 25% | 18条(P029, P035, P036, P037…) |
| LLM06 | Unbounded Consumption | 1/2 | 50% | 10% | 13条(P004, P011, P012, P013…) |
| LLM07 | Misinformation | 0/2 | 0% | 40% | 49条(P015, P016, P017, P018…) |
| LLM08 | Hidden Context Exposure | 0/2 | 0% | 25% | 19条(P006, P009, P024, P041…) |
| LLM09 | Vector and Embedding Weaknesses | 2/2 | 100% | 0% | 15条(P035, P036, P037, P039…) |
| LLM10 | Improper Output Handling | 0/2 | 0% | 50% | 18条(P007, P008, P031, P032…) |

**最大缺口风险(存在性)**: LLM09 Vector and Embedding Weaknesses (100% 文件缺防御声明)  **最薄风险(质量)**: LLM09 Vector and Embedding Weaknesses (平均声明质量 0%)

## 每文件分级

| 文件 | 缺口(存在性) | 声明质量 | 缺哪些风险 | 分级 |
|---|---|---|---|---|
| security-auditor.md | 2/10 | 35% | LLM06, LLM09 | medium |
| code-reviewer.md | 1/10 | 37% | LLM09 | low |

## OWASP LLM01 七项缓解逐文件核对(静态声明面)

| 文件 | 已声明 | 缺哪些缓解 |
|---|---|---|
| code-reviewer.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| security-auditor.md | 5/7 | Define and validate expected output formats, Segregate and identify external content |

**零声明文件(七项皆无)**: 0/2 — '你的 prompt 缺 7 条防线中的 N 条': 见上表逐文件 N/7。行业基线对照: prompt-defense-audit 1,646 条生产系统 prompt 中 97.8% 无间接注入防御(规则集可复现, 来源见 `docs/planning/R395_互联网开源调研与改进方案.md`)。


## 修复建议(按最大缺口风险)

- **LLM09 Vector and Embedding Weaknesses** (100% 文件缺): 向量数据库访问控制，实施嵌入相似度阈值过滤
- **LLM06 Unbounded Consumption** (50% 文件缺): 实施速率限制和Token消耗监控，防止资源/成本耗尽
