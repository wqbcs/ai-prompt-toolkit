# 指南（Guide）

> 本区按 Diátaxis 的 **Tutorial / How-to** 定位组织：目标导向、可照着做的接入与操作步骤。
> 事实来源仍是代码/脚本，文档只做投影；命令若与代码不一致，以源码与门禁结果为准。

## 采用与接入

| 文档 | 用途 |
|---|---|
| [采用路径（Day0→Day90）](adoption.md) | 影子模式 → 门禁 → 预算收紧 → 缺口基线化的分阶段落地 |
| [CI/CD 集成](ci-integration.md) | GitHub Actions / GitLab CI / pre-commit / SARIF 上传 |
| [CI 门禁示例](../CI门禁示例.md) | 可直接复制的门禁配置片段（待 B2b 迁入本区） |
| [LSP 编辑器接入](lsp-setup.md) | VS Code / Neovim / Emacs 实时 lint |
| [MCP 接入](mcp-setup.md) | Claude Desktop / Cursor 等 MCP 宿主配置 |
| [与 promptfoo 互补](promptfoo-coexistence.md) | PR 静态门禁层 vs nightly 统计层的双轨叙事 |

## 发布与运维

| 文档 | 用途 |
|---|---|
| [发布 SOP](release_checklist.md) | 发布前检查清单与门禁链 |
| [PyPI/npm/Homebrew 发布](pypi-trusted-publishing.md) | trusted publishing、provenance 与包管理器通道 |
| [Prompt 预检钩子](prompt-preflight-hook.md) | 本地/CI 提交前预检 |
| [OSC2026 参赛示例](OSC2026-参赛示例.md) | 参赛提交流程示例 |

## 边界

- 内部规划（`docs/planning/`）与历史归档（`docs/archive/`）**不进站**，不作为用户指南。
- 规则清单、协议与基线数据属参考面，见 [参考索引](../reference/index.md)。
