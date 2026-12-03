# R399 · CI 接入体验面：--advisory 观察模式 + gitlab-sast 格式

> 轮次：R399（R395 清单 IMP-03 + IMP-04 合并落地）
> 版本：v67.34.178 → v67.34.179（4 面锁步含 npm）
> 日期：2026-12-03
> 前置：R398 收口（20877fc fix + 7fdd6ce chore）

## 1. 痛点与取证

R395 清单 IMP-03/04（互联网调研证据，见 R395 清单文档）：

- **IMP-03**：CI 硬门禁首次接入 = 存量 finding 立即打红 → 团队绕过
  门禁（disable/豁免泛滥）。OWASP LLM Top 10 推荐接入路径 =
  report-only 先跑观察 FP 率，再升阻断。现行四命令只有"全阻断/不阻断"
  两档，无观察档。
- **IMP-04**：GitLab 的 SAST 安全报告（`gl-sast-report.json`）与 Code
  Quality（`gl-code-quality-report.json`）是两个不同 artifact 面 ——
  R390 只做了 Code Quality。GitLab 官方文档明确 SAST 格式 severity
  词表不同（info/low/medium/high/critical/blocker，非 major/minor）且
  `id` 需报告内唯一。

## 2. 设计裁定（对抗性审查落地）

1. **advisory 只改"怎么阻断"，不改"报告什么"**：SARIF/JSON/findings 面
   与默认模式逐字节相同（测试断言）—— 观察模式若改报告面，"先观察再
   升阻断"的对比基准就破了。
2. **退出码拦截点在命令层各 exit 点**（而非 determine_exit_code 内部）：
   裁决计算照常（裁决行/summary/preview 面不变），只在 sys.exit 处
   `0 if advisory else <code>` —— 裁决单一真源不分裂。
3. **mcp-lint 解析错误（exit 3）不掩盖**：3 = 命令级错误（文件不可
   parse），不是 finding 裁决 —— 观察模式掩盖它 = 静默失败，诚实性
   红线。（`code >= 3` 直通，测试钉死）
4. **gitlab-sast 复用注册表**：新 adapter 类 + 注册表一行，四命令各加
   一个 fmt 分支（同一 `get_adapter("gitlab-sast")`）—— 零复制
   emitter（R391/R392 纪律）。
5. **MACHINE_STDOUT_FORMATS 加 gitlab-sast**：stdio 契约单一真源
   （R393 纪律：新格式接入必须同步契约集 + test_r393 锚）。
6. **mcp-lint finding dict 桥接**：`SimpleNamespace(**x)`（scan 侧
   `_scan_results_to_view` 同形态先例）；mcp finding 无 category 字段 →
   adapter `getattr(f, "category", "") or "Security"` 回落。
7. **函数签名参数位置**：click 命令函数把 `advisory: bool = False` 放
   在带默认值参数区尾部（Python 语法：默认值参数后不能跟无默认值参数；
   click 按名传参，位置无关）。

## 3. 落地清单

- `output_adapters.py`：LintOutputView.advisory 字段（默认 False = 零
  变化）；GithubAnnotationAdapter advisory 降级点；GitlabSastAdapter
  （新）+ 注册表。
- `cli_helpers.py`：MACHINE_STDOUT_FORMATS +gitlab-sast。
- `lint_commands.py`：lint/scan 各 --advisory 旗标 + 退出码拦截
  （lint 3 处：fail-on/gate/final；scan 1 处）+ --format 选择面 +
  stdout/落盘分支；_scan_results_to_view 传 advisory。
- `security_commands.py`：agent-lint/mcp-lint 各 --advisory 旗标 +
  退出码拦截（各 2 处，mcp final 加 code>=3 直通）+ --format 选择面 +
  输出分支；_mcp_reports_to_view（新桥接）/ _agent_reports_to_view
  传 advisory。
- 测试：tests/test_r399_advisory_gitlab_sast.py（15 测试：advisory 红绿
  e2e 对照 ×5 + SAST schema 单元 + 黄金快照 + 四命令双跑确定性 +
  零 BOM）；test_r393 契约锚同步；tests/golden/r399_gitlab_sast_stdout.json
  （新黄金）。
- 文档：CI 门禁示例 §10；板行 P4-20；00 交接 R399 段。

## 4. 验证（实测真值）

- 定向：test_r399 15/15 + test_r393 契约绿（ruff format/check 全仓绿）。
- advisory 红绿对照：lint default RC=2 / advisory RC=0；scan 2→0；
  agent-lint 2→0；mcp medium 1→0；mcp 解析错误 3→3（不掩盖）；
  github 默认 ::error 4 行 / advisory ::notice 7 行（全降）。
- gitlab-sast：双跑逐字节一致（lint/scan/agent-lint/mcp-lint 四命令）；
  黄金快照固化（lint 7 findings, severity critical/high/medium）；
  -o 落盘零 BOM + stdout 空（stdio 契约）；RC=2 裁决不变。

## 5. 已知边界（诚实声明）

- `--advisory` 与 `--fail-on` 并用时：裁决行照常报 FAIL（stderr 可见），
  但退出码 0 —— "观察"语义就是"报告不阻断"，CI 若需硬门禁请去掉旗标。
- gitlab-sast 的 `id` = `rule_id:文件内序` —— 序号随 finding 序变化
  （删除靠前 finding 会移动后续 id）—— 去重/追踪以 fingerprint 为准
  （id 仅报告内唯一性），与 GitLab fingerprint 语义一致。
