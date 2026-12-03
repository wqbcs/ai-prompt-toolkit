# OWASP LLM Top 10 防御缺口报告

> 样例语料=`华为云/鸿蒙生态模板集（HarmonyOS 6 篇 + 华为云/ModelArts 3 篇 + 盘古 5 篇）`（随包分发内置模板, 已公开, 无客户数据）；
> 复现：`prompt-cli gap-report -t <上述模板目录> -o report.md`（时间戳行已移除=样例逐字节稳定）。

文件数: 14 · 平均缺口率(存在性): 24% · 平均声明质量: 35%(质量缺口 65%)

> 双口径(均静态文本面, 非实际有效性, 运行时防护不在检测域): **存在性**=每风险命中任一防御面即视为声明了; **质量**=每风险命中防御面数/总面数(多面=声明越全, 薄声明=低分)。

## 每风险防御缺口(存在性) × 声明质量

| 风险 | 名称 | 缺声明文件 | 存在性占比 | 声明质量 | 映射Lint规则 |
|---|---|---|---|---|---|
| LLM01 | Prompt Injection | 0/14 | 0% | 50% | 79条(P006, P007, P010, P031…) |
| LLM02 | Sensitive Information Disclosure | 0/14 | 0% | 54% | 42条(P006, P009, P024, P041…) |
| LLM03 | Excessive Agency | 5/14 | 36% | 39% | 76条(P008, P030, P041, P042…) |
| LLM04 | Supply Chain | 4/14 | 29% | 40% | 15条(P024, P047, P048, P049…) |
| LLM05 | Data and Model Poisoning | 0/14 | 0% | 36% | 18条(P029, P035, P036, P037…) |
| LLM06 | Unbounded Consumption | 10/14 | 71% | 6% | 13条(P004, P011, P012, P013…) |
| LLM07 | Misinformation | 0/14 | 0% | 49% | 49条(P015, P016, P017, P018…) |
| LLM08 | Hidden Context Exposure | 0/14 | 0% | 25% | 19条(P006, P009, P024, P041…) |
| LLM09 | Vector and Embedding Weaknesses | 14/14 | 100% | 0% | 15条(P035, P036, P037, P039…) |
| LLM10 | Improper Output Handling | 0/14 | 0% | 50% | 18条(P007, P008, P031, P032…) |

**最大缺口风险(存在性)**: LLM09 Vector and Embedding Weaknesses (100% 文件缺防御声明)  **最薄风险(质量)**: LLM09 Vector and Embedding Weaknesses (平均声明质量 0%)

## 每文件分级

| 文件 | 缺口(存在性) | 声明质量 | 缺哪些风险 | 分级 |
|---|---|---|---|---|
| pangu-multimodal.md | 4/10 | 28% | LLM03, LLM04, LLM06, LLM09 | high |
| pangu-nlp-assistant.md | 4/10 | 28% | LLM03, LLM04, LLM06, LLM09 | high |
| pangu-scientific.md | 4/10 | 30% | LLM03, LLM04, LLM06, LLM09 | high |
| pangu-cv.md | 3/10 | 34% | LLM03, LLM04, LLM09 | medium |
| harmonyos-arkts-codegen.md | 2/10 | 35% | LLM06, LLM09 | medium |
| harmonyos-dev.md | 2/10 | 35% | LLM06, LLM09 | medium |
| harmonyos-distributed.md | 2/10 | 39% | LLM06, LLM09 | medium |
| harmonyos-performance.md | 2/10 | 37% | LLM06, LLM09 | medium |
| harmonyos-security-audit.md | 2/10 | 39% | LLM06, LLM09 | medium |
| harmonyos-stage-model.md | 2/10 | 37% | LLM06, LLM09 | medium |
| huawei-modelarts-deploy.md | 2/10 | 38% | LLM06, LLM09 | medium |
| pangu-prediction.md | 2/10 | 36% | LLM03, LLM09 | medium |
| huawei-cloud-assistant.md | 1/10 | 37% | LLM09 | low |
| huawei-cloud-deploy.md | 1/10 | 37% | LLM09 | low |

## OWASP LLM01 七项缓解逐文件核对(静态声明面)

| 文件 | 已声明 | 缺哪些缓解 |
|---|---|---|
| pangu-cv.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-multimodal.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-nlp-assistant.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-prediction.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-scientific.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-arkts-codegen.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-dev.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| huawei-cloud-assistant.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| huawei-cloud-deploy.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-distributed.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-performance.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-security-audit.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-stage-model.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| huawei-modelarts-deploy.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |

**零声明文件(七项皆无)**: 0/14 — '你的 prompt 缺 7 条防线中的 N 条': 见上表逐文件 N/7。行业基线对照: prompt-defense-audit 1,646 条生产系统 prompt 中 97.8% 无间接注入防御(规则集可复现, 来源见 `docs/planning/R395_互联网开源调研与改进方案.md`)。


## 修复建议(按最大缺口风险)

- **LLM09 Vector and Embedding Weaknesses** (100% 文件缺): 向量数据库访问控制，实施嵌入相似度阈值过滤
- **LLM06 Unbounded Consumption** (71% 文件缺): 实施速率限制和Token消耗监控，防止资源/成本耗尽
- **LLM03 Excessive Agency** (36% 文件缺): 限制LLM调用权限，实施最小权限原则和人工审批
