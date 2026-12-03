# R203: CI 门禁与 Code Scanning 示例

## 1. 最小 CI 工作流（fail-on 门禁 + SARIF 上传）

`.github/workflows/prompt-gate.yml`：

```yaml
name: Prompt Quality Gate
on: [push, pull_request]

jobs:
  prompt-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install
        run: pip install ai-prompt-toolkit

      # 门禁: high及以上有finding → 退出码2 → 构建失败
      - name: Lint with fail-on gate
        run: prompt-cli lint -t prompts/ --fail-on high --ci

      # SARIF 上传 GitHub Code Scanning（findings出现在PR Checks）
      - name: Generate SARIF
        run: prompt-cli lint -t prompts/ --format sarif -o prompt-lint.sarif

      - name: Upload SARIF
        uses: github/codeql-action/upload-sarif@v4
        if: always()
        with:
          sarif_file: prompt-lint.sarif

      # 误报基线棘轮: 全局误报率上升超阈值 → 失败（防止规则质量劣化）
      - name: False-positive baseline
        run: python scripts/check_false_positives.py --fail-above 0.10
```

## 2. 退出码语义（与 QualityGate 对齐）

| 退出码 | 语义 | 触发条件 |
|---|---|---|
| 0 | PASS | 无目标级别及以上 finding / verdict=pass |
| 1 | WARN | 仅 medium 级 finding / verdict=warn / 执行层警告 |
| 2 | FAIL | `--fail-on` 级别命中 / verdict=fail / high+ finding（默认模式） |
| 3 | ERROR | 执行层异常（文件不可读、配置错误） |

## 3. 基线回归（Drift Sentinel 最小用法）

```bash
# 首次: 保存基线
prompt-cli lint -t prompts/ --baseline-save

# 此后每次CI: 对比基线（新增/修复/回归三类diff）
prompt-cli lint -t prompts/ --baseline .baseline.json
```

基线文件 `.baseline.json` 建议入库（随 prompt 一起版本化）。

## 4. 误报基线脚本

```bash
python scripts/check_false_positives.py            # 人类可读报告
python scripts/check_false_positives.py --json     # 机器可读
python scripts/check_false_positives.py --fail-above 0.10  # 棘轮门禁
```

样本集: `tests/fixtures/clean_prompts/`（32个干净prompt，新增干净prompt应同步入库）。

## 5. GitHub Actions 行内注解（`--format github`）

无需 Code Scanning 权限，findings 直接出现在 PR 的 Files changed 行内：

```yaml
- name: Lint annotations
  run: prompt-cli lint -t prompts/ --format github
```

- 输出 = 每 finding 一行 workflow command：
  `::error file=prompts/a.md,line=12,col=3,title=prompt-cli (P270)::...`
- 级别映射：critical/high → error，medium → warning，low/info → notice；
- 文件级 finding（无行号）省略 `line/col`；
- 注解只走 stdout（runner 才解释），`--output` 可额外留档；
- 与 `--gate`/`--fail-on` 并用时退出码语义不变（注解是展示面，不改变裁决）。

## 6. GitLab Code Quality（`--format gitlab`）

```yaml
prompt-lint:
  script:
    - pip install ai-prompt-toolkit
    - prompt-cli lint -t prompts/ --format gitlab -o gl-code-quality-report.json || true
  artifacts:
    reports:
      codequality: gl-code-quality-report.json
```

- 字段：`description` / `check_name`(=规则ID) / `fingerprint`(sha256 前32位) /
  `severity`(critical/major/minor/info) / `location.path`(+`lines.begin`)；
- 零 BOM（GitLab 解析器拒绝 BOM）；
- fingerprint 不含行号 → 行移动不会产生"新问题"；同 rule+描述同文件按 GitLab
  语义折叠为一条；
- 想让流水线因 finding 失败：保留上面的 `|| true` 交给 Code Quality 展示，或
  另加一步 `prompt-cli lint -t prompts/ --fail-on high` 作硬门禁（推荐两者并存）。

## 7. agentic 文件扫描进 Code Scanning / PR 注解 / GitLab（`agent-lint --format`）

`agent-lint` 的格式面与 `lint` **同一适配器注册表**（R391），三路都能直接用：

```yaml
# ① Code Scanning（SARIF）
- run: prompt-cli agent-lint -t . --format sarif -o agent.sarif
- uses: github/codeql-action/upload-sarif@v4
  with:
    sarif_file: agent.sarif

# ② PR 行内注解（无需 Code Scanning 权限, 注解走 stdout）
- run: prompt-cli agent-lint -t . --format github

# ③ GitLab Code Quality artifact
- run: prompt-cli agent-lint -t . --format gitlab -o gl-code-quality-report.json
```

覆盖 SKILL.md / AGENTS.md / CLAUDE.md / GEMINI.md / `.claude/agents/*.md`（subagent）/
MCP manifest；SARIF 复用 `lint --format sarif` 同一生成器（rule metadata /
agentPrompt / 仓库相对 uri）。

**agent finding 是文件级**（无 `line/col`）：定位是切片锚
`::skill:<file>::frontmatter:<key>`，锚内嵌在消息文本前缀里。frontmatter 字段
没有稳定行号（加一行就整体位移），行号化会把"行移动"变成"新问题"，因此：
GitHub 注解省略 `line/col`、GitLab 不写 `lines.begin`、SARIF 不写 `region`；
GitLab 指纹刻意不含行号 —— 同一缺陷在文件里移动不会刷成新问题。

策略类检查（`AGT-201~204`：缺 frontmatter / 缺 required 字段 / subagent 未声明
工具面 / 近似拼写）默认**不阻断** `--fail-on high`，详见
[agentic 面扫描指南](guide/agent-config-lint.md#frontmatter-策略检查agt-201204--p4-13)。

## 8. 安全扫描进 CI（`scan --format sarif|github|gitlab`）

`scan` 与 `lint`/`agent-lint` 共用同一输出适配器（R392），三路机器格式都可用；
扫描裁决（退出码 / finding 面 / Risk Score）不变，只多一条输出通道。

```yaml
# ① Code Scanning（含注入族的真实行号 region）
- run: prompt-cli scan -t . --format sarif -o scan.sarif
- uses: github/codeql-action/upload-sarif@v4
  with:
    sarif_file: scan.sarif

# ② PR 行内注解（brownfield: 只看本次变更文件, 免基线）
- run: prompt-cli scan --new-from-rev origin/main --format github

# ③ GitLab Code Quality artifact
- run: prompt-cli scan -t . --format gitlab -o gl-code-quality-report.json
```

**location 契约（R392 修复）**：注入族（`INJ-*`）finding 现在带标准
`L:<line>` 定位 —— 此前写的是自然语言 `line N`，解析端读不出来，导致 SARIF 无
`region`、注解无 `line=`、编辑器按文件级处理（实测 49 条 golden 探针 finding 受影响）。
`parse_location` 仍**兼容**旧的 `line N` 形态（旧报告/第三方 emitter 不丢定位），
但 `full_text` 之类的非结构化字符串一律按文件级处理，不猜行。

## 9. 机器通道 stdio 契约（`lint` / `agent-lint` / `mcp-lint` / `scan`）

四个命令同一条契约（R393，源头是 6 处实测破损：`lint --format sarif` 零产物、
`--fail-on`/`--gate` 裁决行追加在 JSON 后面导致整体不可 parse、`--gate -o` 的
artifact 里没有 `quality_gate`、`--format cli -o` 提示成功却零字节）：

| 场景 | stdout | stderr |
|---|---|---|
| `--format json\|sarif\|gitlab`（无 `-o`） | **产物本体**（整段可 parse） | 裁决/提示行 |
| `--format json\|sarif\|gitlab`（有 `-o`） | **空** | 落盘提示 + 裁决行 |
| `--format github` | 注解逐行（`::error ...`） | 落盘提示 + 裁决行 |
| `--format github -o f` | 注解逐行（主通道不变） | 落盘提示 |
| `--format summary` | digest（首行含退出码） | 无（裁决已内嵌） |
| `--format cli`（默认） | 人读输出 + `报告:` 提示 | 错误/警告 |

要点：

- **裁决信息不消失，只换通道**：`Fail-on门禁` / `Quality Gate` / `Agent门禁` /
  `MCP门禁` 全部进 stderr，CI 日志仍可见；JSON 侧以退出码 + artifact 表达。
- **`--gate -o r.json` 的 artifact 含 `quality_gate`**（`verdict`/`summary`），
  机器消费者不必再解析 stderr。
- **`--format cli -o r.json` 真写文件**（结构化 JSON），不再"提示成功 + 零字节"。
- 管道用法因此可以放心：`prompt-cli lint -t . --format sarif | jq '.runs[0].results'`。

`token` 同口径（R394：`--format` 此前是死选项 —— 传 json 仍打人类可读表格）：

```bash
# 机器面: stdout 只有 JSON; 有 -o 时 stdout 为空, 提示走 stderr
prompt-cli token -t prompts/ --format json | jq '.files[].analysis.estimate.estimated_tokens'
prompt-cli token -t prompts/ --format json -o token-report.json
# 多模型成本对比同样支持落盘（此前 --compare 会静默忽略 -o）
prompt-cli token -t prompts/ --compare --format json -o token-compare.json
```

三个 `-o` 产物的 CI 用法不变：

```yaml
- run: prompt-cli lint -t . --format sarif -o lint.sarif          # Code Scanning
- run: prompt-cli lint -t . --format json  -o lint.json --gate     # artifact + 退出码门禁
- run: prompt-cli scan -t .  --format gitlab -o gl-code-quality-report.json
```

## 10. GitLab SAST 与观察模式（`gitlab-sast` / `--advisory`，R399）

### GitLab SAST 管线（`--format gitlab-sast`）

GitLab 的 SAST 安全报告（`gl-sast-report.json`）与 Code Quality
（`gl-code-quality-report.json`）是两个不同 artifact 面。四命令
（lint/scan/agent-lint/mcp-lint）都支持：

```yaml
prompt-sast:
  stage: test
  script:
    - pip install ai-prompt-toolkit
    - prompt-cli scan -t prompts/ --format gitlab-sast -o gl-sast-report.json || true
  artifacts:
    reports:
      sast: gl-sast-report.json
```

与 `gitlab`（Code Quality）格式的差异（按 GitLab 官方 schema）：

| 字段 | gitlab（Code Quality） | gitlab-sast（SAST） |
|---|---|---|
| severity 词表 | info/minor/major/critical/blocker | info/low/medium/high/critical/blocker |
| id | 无 | 报告内唯一（`rule_id:文件内序`） |
| category | 无 | 有（缺省 `Security`） |
| fingerprint | 稳定去重键 | 同一把尺（稳定去重键） |

### 观察模式（`--advisory`）

首次接入 CI 门禁时，存量 finding 会立即打红。`--advisory` 是
OWASP 推荐接入路径的"先观察"档：

```bash
# 第 1 周: 观察 —— 注解全降 ::notice（不阻断 PR）+ 退出码恒 0
prompt-cli lint -t prompts/ --format github --advisory
# 第 2 周起: 确认 FP 率可接受后去掉旗标, 升为硬门禁
prompt-cli lint -t prompts/ --fail-on high
```

语义边界：

- **只改"怎么阻断"，不改"报告什么"**：SARIF/JSON/findings 面与默认
  模式逐字节相同（测试钉死）—— 观察与阻断的对比基准不破。
- 裁决行（`Fail-on门禁` / `Quality Gate` 等）照常进 stderr —— 观察期
  日志仍能看到"哪些会红"。
- **mcp-lint 解析错误（exit 3）不被掩盖** —— 命令级错误不是 finding
  裁决，观察模式不吞它。
