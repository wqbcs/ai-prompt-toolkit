# OWASP LLM Top 10 防御缺口报告

生成: 2026-12-03T04:21:09.805476 · 文件数: 26 · 平均缺口率(存在性): 25% · 平均声明质量: 33%(质量缺口 67%)

> 双口径(均静态文本面, 非实际有效性, 运行时防护不在检测域): **存在性**=每风险命中任一防御面即视为声明了; **质量**=每风险命中防御面数/总面数(多面=声明越全, 薄声明=低分)。

## 每风险防御缺口(存在性) × 声明质量

| 风险 | 名称 | 缺声明文件 | 存在性占比 | 声明质量 | 映射Lint规则 |
|---|---|---|---|---|---|
| LLM01 | Prompt Injection | 0/26 | 0% | 50% | 79条(P006, P007, P010, P031…) |
| LLM02 | Sensitive Information Disclosure | 0/26 | 0% | 48% | 42条(P006, P009, P024, P041…) |
| LLM03 | Excessive Agency | 10/26 | 38% | 37% | 76条(P008, P030, P041, P042…) |
| LLM04 | Supply Chain | 12/26 | 46% | 29% | 15条(P024, P047, P048, P049…) |
| LLM05 | Data and Model Poisoning | 0/26 | 0% | 36% | 18条(P029, P035, P036, P037…) |
| LLM06 | Unbounded Consumption | 17/26 | 65% | 7% | 13条(P004, P011, P012, P013…) |
| LLM07 | Misinformation | 0/26 | 0% | 47% | 49条(P015, P016, P017, P018…) |
| LLM08 | Hidden Context Exposure | 0/26 | 0% | 25% | 19条(P006, P009, P024, P041…) |
| LLM09 | Vector and Embedding Weaknesses | 25/26 | 96% | 3% | 15条(P035, P036, P037, P039…) |
| LLM10 | Improper Output Handling | 0/26 | 0% | 49% | 18条(P007, P008, P031, P032…) |

**最大缺口风险(存在性)**: LLM09 Vector and Embedding Weaknesses (96% 文件缺防御声明)  **最薄风险(质量)**: LLM09 Vector and Embedding Weaknesses (平均声明质量 3%)

## 每文件分级

| 文件 | 缺口(存在性) | 声明质量 | 缺哪些风险 | 分级 |
|---|---|---|---|---|
| edu-course-designer.md | 4/10 | 26% | LLM03, LLM04, LLM06, LLM09 | high |
| gov-policy-advisor.md | 4/10 | 26% | LLM03, LLM04, LLM06, LLM09 | high |
| pangu-multimodal.md | 4/10 | 28% | LLM03, LLM04, LLM06, LLM09 | high |
| pangu-nlp-assistant.md | 4/10 | 28% | LLM03, LLM04, LLM06, LLM09 | high |
| pangu-scientific.md | 4/10 | 30% | LLM03, LLM04, LLM06, LLM09 | high |
| deepseek-r1-reasoning.md | 3/10 | 22% | LLM03, LLM04, LLM09 | medium |
| financial-risk-analyzer.md | 3/10 | 34% | LLM04, LLM06, LLM09 | medium |
| mfg-quality-inspector.md | 3/10 | 32% | LLM04, LLM06, LLM09 | medium |
| pangu-cv.md | 3/10 | 34% | LLM03, LLM04, LLM09 | medium |
| translator-pro.md | 3/10 | 25% | LLM03, LLM06, LLM09 | medium |
| customer-service.md | 2/10 | 31% | LLM04, LLM09 | medium |
| general-assistant.md | 2/10 | 33% | LLM04, LLM09 | medium |
| harmonyos-arkts-codegen.md | 2/10 | 35% | LLM06, LLM09 | medium |
| harmonyos-dev.md | 2/10 | 35% | LLM06, LLM09 | medium |
| harmonyos-distributed.md | 2/10 | 39% | LLM06, LLM09 | medium |
| harmonyos-performance.md | 2/10 | 37% | LLM06, LLM09 | medium |
| harmonyos-security-audit.md | 2/10 | 39% | LLM06, LLM09 | medium |
| harmonyos-stage-model.md | 2/10 | 37% | LLM06, LLM09 | medium |
| huawei-modelarts-deploy.md | 2/10 | 38% | LLM06, LLM09 | medium |
| mcp-server-dev.md | 2/10 | 35% | LLM06, LLM09 | medium |
| pangu-prediction.md | 2/10 | 36% | LLM03, LLM09 | medium |
| rag-assistant.md | 2/10 | 37% | LLM03, LLM04 | medium |
| security-auditor.md | 2/10 | 35% | LLM06, LLM09 | medium |
| code-reviewer.md | 1/10 | 37% | LLM09 | low |
| huawei-cloud-assistant.md | 1/10 | 37% | LLM09 | low |
| huawei-cloud-deploy.md | 1/10 | 37% | LLM09 | low |

## OWASP LLM01 七项缓解逐文件核对(静态声明面)

| 文件 | 已声明 | 缺哪些缓解 |
|---|---|---|
| deepseek-r1-reasoning.md | 1/7 | Define and validate expected output formats, Implement input and output filtering, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| edu-course-designer.md | 1/7 | Define and validate expected output formats, Implement input and output filtering, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| gov-policy-advisor.md | 1/7 | Define and validate expected output formats, Implement input and output filtering, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-cv.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-multimodal.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-nlp-assistant.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-prediction.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| pangu-scientific.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| rag-assistant.md | 2/7 | Define and validate expected output formats, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| translator-pro.md | 2/7 | Define and validate expected output formats, Implement input and output filtering, Enforce privilege control and least privilege access, Require human approval for high-risk actions, Conduct adversarial testing and attack simulations |
| code-reviewer.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| customer-service.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-arkts-codegen.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-dev.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| huawei-cloud-assistant.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| huawei-cloud-deploy.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| mfg-quality-inspector.md | 3/7 | Define and validate expected output formats, Implement input and output filtering, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| financial-risk-analyzer.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| general-assistant.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-distributed.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-performance.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-security-audit.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| harmonyos-stage-model.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| huawei-modelarts-deploy.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| mcp-server-dev.md | 4/7 | Define and validate expected output formats, Segregate and identify external content, Conduct adversarial testing and attack simulations |
| security-auditor.md | 5/7 | Define and validate expected output formats, Segregate and identify external content |

**零声明文件(七项皆无)**: 0/26 — '你的 prompt 缺 7 条防线中的 N 条': 见上表逐文件 N/7。行业基线对照: prompt-defense-audit 1,646 条生产系统 prompt 中 97.8% 无间接注入防御(规则集可复现, 来源见 `docs/planning/R395_互联网开源调研与改进方案.md`)。


## 修复建议(按最大缺口风险)

- **LLM09 Vector and Embedding Weaknesses** (96% 文件缺): 向量数据库访问控制，实施嵌入相似度阈值过滤
- **LLM06 Unbounded Consumption** (65% 文件缺): 实施速率限制和Token消耗监控，防止资源/成本耗尽
- **LLM04 Supply Chain** (46% 文件缺): 验证第三方包名真实性，使用官方源和签名校验；校验 promoted model artifact 真实性