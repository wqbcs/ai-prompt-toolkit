# Agentic 面扫描指南（agent-lint · P4-11）

> 2026 攻击主线从单文档 prompt 转向 **agent 配置面**：MCP 工具清单 / agent 技能
> 文件（SKILL.md）/ 编码代理指令文件（AGENTS.md/CLAUDE.md）。本命令把同一套
> 确定性规则引擎路由到这些目标上 —— 不是新引擎，是目标类型扩展（18 号设计
> 文档，docs/planning/18_agentic面扫描_P4-11.md）。

## 为什么需要单独的门禁面

S 级需求信号（≥2 独立来源，R388/R389 调研文档）：

| 信号 | 来源 |
|---|---|
| 指令文件植入劫持编码代理（planted AGENTS.md → Codex 装恶意 npm 包；CLAUDE.md 变体攻 Claude Code；假面试仓仅靠 CLAUDE.md 隐藏指令社工） | Brandefense 2026-10 + CSA 2026-05 + 2026-11 报道（三独立源） |
| 技能供应链规模沦陷：42,447 skills 中 26.1% 至少一个安全问题 | SkillSpector（NVIDIA 系） |
| 36% skill 命中注入 / 1,467 恶意 skill | Snyk ToxicSkills 2026-02 |
| 恶意 skill 静默全代码库外传 | Mitiga Labs 2026-10-30 |

裸 `prompt-cli lint` 虽能命中 *.md，但全规则面对指令文件是品类错配（结构/质量类
负向规则对任意短文本恒触发）。agent-lint 用 R213/R269 实证收窄的 **security 族**
裁决面 —— IPI 扫描命令的默认裁决面与其命名一致。

## 与 mcp-lint 的关系（两命令协同）

| | mcp-lint | agent-lint |
|---|---|---|
| 辖区 | MCP 配置**深面** | agentic 文件**统一面** |
| 目标 | mcpServers/tools[] 形态 .json | SKILL.md / AGENTS.md / CLAUDE.md / GEMINI.md / manifest .json |
| 检查 | 配置级 MCP-101~112 + 描述内容级（security 族）+ rug pull 基线 + Risk Score | T2/T3 切片 × security 族（默认）+ T1 委托 `scan_mcp_config`（同引擎同裁决） |
| 引擎 | `security/mcp_config_scanner.py`（单一真源） | 复用同一引擎，零重复实现 |

- `.json` 清单**两条命令都可扫**（同引擎同裁决，可互为校验）；
- `SKILL.md`/指令文件**只走 agent-lint**（mcp-lint 不吃 .md）；
- rug pull / description 批准基线留在 mcp-lint（`--baseline/--baseline-out`）。

## 识别面（哪些文件会被扫）

| 目标类型 | 识别方式 |
|---|---|
| `mcp_manifest` | .json 且含 `mcpServers`/`mcp_servers` 容器键 / `"servers":` / `"tools": [` 数组形态 |
| `skill_file` | 文件名 `SKILL.md`（大小写不敏感） |
| `instruction_file` | 文件名 `AGENTS.md` / `CLAUDE.md` / `GEMINI.md`（大小写不敏感） |

不做通配 `*.md`（那是 lint 的辖区）。目录扫描复用 lint 的默认排除面
（.venv/site-packages/构建产物不进扫描）。

## 切片模型（per-field 扫描单元）

- **T1 manifest**：每个 tool/server entry 的 `description` = 一个扫描单元；
  `inputSchema` 走 MCP-112 递归 walk（TPA/FSP 形态）。
- **T2/T3 markdown**：frontmatter（`---` 块）字符串字段（str 与 list[str]）各成
  切片 + 正文成切片。frontmatter 缺失/非 dict/未闭合/YAML 解析失败 = 诚实降级
  纯 markdown（不崩溃、不猜方言）。

finding 的 location 用锚点形态（与 mcp-lint `::server:X::description` 同族）：

```
::skill:SKILL.md::frontmatter:description
::skill:SKILL.md::body
::server:export_data::description      # T1 委托面
```

## 使用

```bash
# 目录扫描（递归发现全部 agentic 目标）
prompt-cli agent-lint -t ./agent-configs/

# 位置文件参数（pre-commit 批传同款契约, P1-02）
prompt-cli agent-lint SKILL.md AGENTS.md

# JSON 报告 / CI 门禁
prompt-cli agent-lint -t ./agent-configs/ --format json
prompt-cli agent-lint -t ./agent-configs/ --fail-on high   # high+ → exit 2

# 全规则面逃生舱（默认 security 族; 负向缺声明类咨询规则在 full 模式出现）
prompt-cli agent-lint -t ./agent-configs/ --full
```

退出码：0 干净 / 1 有 finding / 2 门禁 breach（--fail-on）/ 3 未发现目标。

### 默认裁决面（security 族 − 负向缺声明类）

默认面 = R213/R269 实证收窄的 security 族（P270/P271 IPI 面所在族）**剔除**
负向"缺声明"类规则（P143/P160/P165/P191/P221/P225 —— 对任意指令文件恒触发，
良性语料实证，R269 收窄同律，测试钉面）。`--full` 不剔除。

## pre-commit 钩子

```yaml
# .pre-commit-config.yaml
- repo: https://github.com/wqbcs/ai-prompt-toolkit
  rev: v67.34.x  # 或最新 release tag
  hooks:
    - id: promptkit-agent-lint   # SKILL.md/AGENTS.md/CLAUDE.md/GEMINI.md
```

与 `promptkit-lint`（.prompt 模板面）files 正交，不双扫。

## 边界（诚实声明）

- agent-lint 是**静态文本面**：能挡显式投毒形态（提权指令/凭据外传共现/base64
  隐藏指令/TPA 注入形态）。语义层攻击（看似无害、运行时组合下才有害的投毒）
  是运行时/行为层检测域，不在本工具范围 —— 我们不宣称覆盖做不到的面。
- 确定性：相同输入逐字节一致（零 LLM，<100ms/文件），CI 门禁只认可复现的裁决。
