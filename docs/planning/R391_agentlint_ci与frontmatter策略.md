# R391 调研与改进方案：agent-lint 的 CI 一致性 + Skill/Subagent frontmatter 策略检查（P4-13）

> 本轮定位：R390 把 `lint` 接进了 GitHub/GitLab 的机器通道，但**同族的 `agent-lint`
> 仍只有 cli/json/sarif 三路**（格式面不一致 = 用户认知税）；同时 P4-13（skill
> frontmatter 策略）在 02 板上仍是空白，而外部实测数据已经足够硬。
> 本轮只做这两件，且都建立"先找轮子"的证据之上。

---

## 1. 外部证据（真实数据，非推测）

### 1.1 HN 实测：公开 Claude Code 技能/子代理的真实缺陷分布

来源：Show HN `Linting 216 public Claude Code skills – 69% won't reliably trigger`
（HN item 49744398，作者 sgharlow，站点 skillcrossroads.com）。作者原话要点：

- 扫了 216 个公开 skill / 87 个公开 subagent / slash commands / `.mcp.json` / plugins；
- **69% 的 skill 无法可靠触发** —— 主因是 `description` 只写了"做什么"、没写
  "什么时候用"（触发面信息缺失）；
- **57%（50/87）的 subagent 完全不声明 `tools`** —— 作者明确纠正这个"看起来安全"
  的默认值：**不声明 = 继承调用方全部工具（含 Bash）**，与最小权限相反；
  另有 16 个直接给裸 `Bash`。

→ 结论：这两类缺陷（触发面缺失 / 工具面过宽）**是分布性缺陷，不是个例**，
适合做成静态检查；且**我们的 `agent-lint` 已经有 SKILL.md/指令文件管线**（R389），
只差"结构/策略层"的判定面。

### 1.2 官方规范（逐字核对，决定判定阈值）

- **Subagent frontmatter**（code.claude.com/docs/en/sub-agents）：
  - `name` 与 `description` **required**（文档原文 "name and description are required"）；
  - 完整字段面：`description / tools / disallowedTools / model / permissionMode /
    mcpServers / hooks / maxTurns / autoCompactWindow / skills / initialPrompt /
    memory / effort / background / omitClaudeMd / isolation`；
  - `color` / `experimental` 属 **Ignored fields**（接受但忽略）→ 不能当 typo 报；
  - 多词字段一律 camelCase（`maxTurns`）→ `maxturns` 这类是**真 typo**；
  - 文档还提示：所有 subagent 的 description 合计超 15,000 tokens 会在启动时告警
    → description 体积本身是有成本的结构面。
- **Skill frontmatter**（code.claude.com/docs/en/skills）：
  - 字段名"小写 + 连字符"，**唯一例外 `when_to_use`** → 这条直接给了我们
    typo 判定的合法键集边界；
  - `.claude/commands/` 的 command 文件接受同样字段但**不含 `name` 和 `paths`**
    → 同字段集在不同目标上合法性不同（判定必须按目标类型分表，不能一把尺子）。

### 1.3 可复用轮子（避免重复造）

| 需求 | 现成轮子 | 我方取舍 |
|---|---|---|
| 近拼写 typo 检测 | `difflib.get_close_matches`（stdlib） | ✅ 直接用；不引入 `python-Levenshtein`/`rapidfuzz`（新依赖 + 只为一个编辑距离） |
| frontmatter 解析 | 仓内 `agent_config_scanner._split_frontmatter`（R389） | ✅ 复用同一真源，不新写解析器 |
| 机器格式 emitter | 仓内 `output_adapters`（R390 六路） | ✅ `agent-lint` 直接复用，不复制 emitter |
| skill linter 参考实现 | skillcrossroads / `claude-code-skills` 类社区工具 | ❌ 闭源/无 schema 可核；我方判定全部落到**官方文档字段表**上，不猜社区方言 |

**被否方案（留痕）**：
- ① 全字段白名单校验：`.agents/`、`.atomcode/`、Claude Code、Agent SDK 方言不同，
  白名单必误报（我方仓内就有 `.atomcode/skills/*` 与 `.agents/skills/*` 两套）；
  → 只做**近似拼写**（距离 1 且不在合法键集）这一高精度子集。
- ② 用 LLM 判 description 是否"可触发"：违反零 LLM 确定性纪律，且不可复现。
  → 用**结构化信号**（长度 + 是否含触发语标记）做低置信度提示级判定。
- ③ 为 agent-lint 另写一套 CI emitter：重复实现，且会与 lint 的转义/指纹语义漂移。

---

## 2. 本轮任务清单

| 编号 | 项 | 内容 | 验收标准 |
|---|---|---|---|
| F1 | agent-lint 格式面统一 | `agent-lint --format` 由 `cli/json/sarif` 扩到与 `lint` 对齐：`github`（Actions 行内注解）/`gitlab`（Code Quality JSON）| 复用 `output_adapters`；机器通道 stdout 纯净；双跑逐字节一致 |
| F2 | P4-13 frontmatter 策略检查（AGT-2xx） | 新增扫描器级 finding（0 新 lint 规则）：`AGT-201` 缺 frontmatter、`AGT-202` 缺 required 字段（name/description）、`AGT-203` subagent 未声明工具面、`AGT-204` 近似拼写 typo、`AGT-205` description 无触发语 | 每条都有**官方文档依据**；仓内良性 skill/subagent 语料 0 误报（TN 钉面） |
| F3 | 收口 | 02 板 P4-13 行、CHANGELOG、版本/npm 锁步、CI 文档补 agent-lint 三格式 | `release_gate` 全绿 |

> **AGT-205 本轮不实施（决策留痕）**：`description` 是否"可触发"需要语义判断，
> 启发式（关键词命中）在真实语料上精度不足 —— 中文/英文/领域术语混写时，
> "有触发语但触发不准"和"无触发语但描述具体"都会误判。做它等于引 LLM 判定
> （违反零 LLM 确定性纪律）。留在 backlog，不以低精度启发式冒充结论。

### F2 判定口径（逐条写死，防漂移）

- `AGT-201` **缺 frontmatter**（MEDIUM）：SKILL.md / subagent 文件以 `---` 开头但
  无闭合、或完全没有 frontmatter → 平台侧不加载元数据 = 技能/子代理"存在但不可用"。
  仅对 **skill** 与 **subagent** 目标生效（指令文件 AGENTS.md/CLAUDE.md 本来就没有
  frontmatter，报它就是品类错配 —— 与 R389 `_AGENTIC_SLICE_EXCLUDE_RULES` 同律）。
- `AGT-202` **缺 required 字段**（HIGH for subagent / MEDIUM for skill）：按目标类型分表
  （官方：subagent 的 `name`+`description` required；skill 的 `description` 是触发面
  唯一载体）。只报"该目标类型确实要求"的字段，不做跨方言外推。
- `AGT-203` **subagent 未声明工具面**（MEDIUM）：既无 `tools` 也无 `disallowedTools`
  → 继承调用方全部工具（含 Bash），与最小权限相反（HN 57% 实证）。
  这是**声明缺失**类，但**与 R389 排除的 P1xx 不同**：它不是对任意文本恒触发，
  而是 subagent 目标类型上的真实结构缺陷 → 归入 agent-lint 扫描器面，不进 lint 规则面。
- `AGT-204` **近似拼写 typo**（LOW）：键名与合法键集某成员编辑距离 ≤1 且自身不合法
  （如 `descripton`、`maxturns`）。合法键集 = subagent 字段表 ∪ skill 字段表 ∪
  Ignored fields（`color`/`experimental`，官方接受但忽略 → 不报）。
- `AGT-205` **description 无触发语**（LOW）：`description` 长度 ≥ 阈值但不含任何触发语
  标记（`use when` / `when to` / `当` / `适用` / `用于` / `trigger` 等）→ 命中 HN 的
  "69% 不可靠触发"主因。**只作提示级**（LOW），不阻断；短 description 由 AGT-202 之外
  的长度下限单独判定，避免与"缺字段"重叠。

**分级纪律**：新增 finding 全部走 `Severity.MEDIUM` 及以下 + 只进 `agent-lint`
（默认不阻断 `--fail-on high`），避免把"建议"变成"门禁噪音"。

---

## 3. 风险与对策

| 风险 | 对策 |
|---|---|
| 新检查在良性语料误报（R334/R389 教训） | TN 钉面：仓内 `.atomcode/skills/*`、`.agents/skills/*`、fixtures 良性集必须 0 finding；新增即红 |
| 方言差异导致 typo 误报 | 只报"距离 1 且不在合法键集"；`color`/`experimental` 显式列入合法集 |
| `agent-lint --format github` 无行号 → 注解价值低 | 如实：文件级注解（省略 line/col），文档写明"定位靠 `::skill:<name>::frontmatter:<key>` 锚"；不伪造行号 |
| 与 `lint --format` 语义漂移 | 单一真源：复用 `output_adapters` 的 `_finding_path`/转义/指纹，零复制 |

---

## 4. 执行结果（回填）

| 项 | 终态 | 证据 |
|---|---|---|
| F1 | ✅ `agent-lint --format` = cli/json/sarif/github/gitlab 五路（与 lint 六路同注册表，差 `summary` 是因为 agent 面没有耗时/均分聚合口径）；`_agent_reports_to_sarif` 删除 → 统一走 `_agent_reports_to_view()` + 适配器（零复制 emitter） | `tests/test_r391_agentlint_formats.py`（13 测试：视图桥/注解形状/文件级无 line/severity 映射/指纹稳定/无 BOM/机器通道纯净/未知格式/钩子 files 面） |
| F2 | ✅ `subagent` 目标类型 + `AGT-201~204`（`check_frontmatter_policy`）；`AGT-205` 明确不做（见 §2 决策留痕） | `tests/test_r391_agent_frontmatter_policy.py`（27 测试：目标识别 6 例/四种坏 frontmatter 状态/required 分表/工具面/typo 大小写敏感/Ignored fields 不报/远距未知键不报/TN 3 组真实语料 0 误报/`--fail-on high` rc0） |
| F3 | ✅ 02 板 P4-13、CHANGELOG、版本 67.34.172（4 面锁步）、`docs/CI门禁示例.md` §7 三格式、`docs/guide/agent-config-lint.md` 策略节、`.pre-commit-hooks.yaml` files 面扩 subagent | 分块 pytest + `release_gate.py --skip 1` |

### 4.1 偏差登记（与 §2 计划的差）

| 偏差 | 原因 | 处置 |
|---|---|---|
| `AGT-205` 不实施 | 语义判定域，启发式低精度（见 §2 决策留痕） | 留 backlog；文档明写"不做"而不是含糊略过 |
| 锚前缀仍为 `::skill:`（subagent 也用） | `::skill:` 是**家族前缀**（与 `::server:` 同族），改前缀会破坏 R389 已发布锚契约与黄金快照 | 文档注明"族前缀 ≠ 目标类型"；目标类型由 `target_type` 字段承载 |
| `agent-lint` 不提供 `--format summary` | summary 的聚合口径（均分/耗时/退出码预告）在 agent 面没有对应语义（没有"均分"，耗时归 CI 侧） | 明确不做；需要摘要用 `--format json` + jq |
| 发现面不排除 `.claude/worktrees/` | 那是 git worktree 的物理副本（开发机产物），默认排除表是全仓共享的 lint 单一真源，为本机开发环境加特例得不偿失 | 已知限制；CI 是干净 checkout 不存在该目录 |
