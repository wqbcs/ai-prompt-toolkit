# AI Prompt Toolkit 文档站

**确定性的 LLM 提示词静态门禁**（prompt 的 ESLint）：每次裁决逐字节一致 · 零 LLM 成本 · <100ms/文件 · 离线可跑。

## 60 秒体验

```bash
# 免安装（任选其一）
pipx run --spec ai-prompt-toolkit prompt-cli lint <file>
uvx --from ai-prompt-toolkit prompt-cli lint <file>
npx ai-prompt-toolkit lint <file>

# 或安装
pip install ai-prompt-toolkit
prompt-cli lint -s my_prompt.md
```

## 文档导航

| 区域 | 入口 | 内容 |
|------|------|------|
| **采用路径** | [adoption.md](guide/adoption.md) | Day0 影子模式 → Day1 门禁 → Day30 预算收紧 → Day90 缺口基线化 |
| **CI/CD 集成** | [ci-integration.md](guide/ci-integration.md) · [CI门禁示例.md](CI门禁示例.md) | GitHub Action / pre-commit / SARIF / 门禁链 |
| **编辑器** | [lsp-setup.md](guide/lsp-setup.md) | LSP 实时 lint + Quick Fix |
| **MCP** | [mcp-setup.md](guide/mcp-setup.md) | Claude/Cursor 等 MCP 宿主接入 |
| **规则文档** | [rules.md](reference/rules.md) | 271 条规则逐条文档（搜索框可直接检索规则 ID） |
| **生态定位** | [promptfoo-coexistence.md](guide/promptfoo-coexistence.md) | 与 promptfoo 互补：PR gate 确定性层 vs nightly 统计层 |
| **合规映射** | [provider-matrix.md](reference/provider-matrix.md) · [mitre-atlas-mapping.md](reference/mitre-atlas-mapping.md) | 厂商矩阵 / MITRE ATLAS |
| **可信度证据** | [known_misses.md](reference/known_misses.md) · [operating_curve.md](reference/operating_curve.md) · [gap_report.md](reference/gap_report.md) | 已知漏检台账 / 双基线时间序列 / 缺口报告 |

## 关键数字

- **271** 条 Lint 规则（**183** 条可自动修复：`--fix` 默认应用 116 条安全子集，修复引擎/LSP Quick Fix 再覆盖另 67 条）
- **712** 探针双基线：漏检率 **0.00%**，误报率 **0.81%**@60 干净样本
- **7572** 测试全绿 · 版本 **v67.34.176**

仓库：[github.com/wqbcs/ai-prompt-toolkit](https://github.com/wqbcs/ai-prompt-toolkit)
