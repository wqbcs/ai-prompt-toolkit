# R394 方案：CLI 死选项普查（P4-16）

> R393 收口后, 交接文档留了一句「下一轮候选: `evaluate`/`ab-test` 等其余命令的 stdio
> 契约普查」。本轮换了个更狠的问法: **不是找"输出不干净", 而是找"选项根本没接线"**。
> 一条 15 行 AST 扫描就翻出 4 处 —— 而且每一处都对应一个用户能感知的功能缺失。

---

## 1. 取证：死选项清单（v67.34.174 基线）

扫描器（可复跑）:

```python
for fn in 所有带 @click.option/@click.argument 的函数:
    unused = 参数名 - 函数体内出现的 Name
```

结果（4 处，人工复核均为**真死选项**，非误报）:

| # | 命令 / 选项 | 声明文案 | 实际行为 |
|---|---|---|---|
| 1 | `token --format json` | "输出格式" | 函数体从不读 `fmt` —— 传 json 仍打 emoji 表格 |
| 2 | `token --compare -o` | "报告输出路径" | `-o` 只在非 compare 分支写 → 对比模式静默丢弃 |
| 3 | `eval-multi --quick` | "仅评估TOP10核心维度" | 从不读 `quick` —— 照样跑满 130 维 |
| 4 | `compile --config` | "编译配置YAML文件路径" | 从不读 `config` —— 传了零效果 |
| 5 | `init --non-interactive` | "非交互模式" | 从不读 —— 传不传同一套行为 |

> 4 个函数、5 个选项（`token` 占两个）。同一批命令的连带缺陷:
> `eval-multi` 的 Markdown 表头用 `"|".join(f" {n} |")` → 分隔符与单元格自带竖线叠加,
> 产出 `| 维度 | a.md || b.md |`（多一列空单元格）;`init --ci` 帮助文案承诺
> 「GitHub Action + Docker + pre-commit」, 实际只写 workflow。

## 2. 为什么这类缺陷能活这么久

- **click 不校验**：`@click.option` 只是声明, 参数没用到不报错（不像 mypy 的未使用变量有 flag）。
- **没有 golden 覆盖**：测试只跑"有输出的路径"。死选项的典型症状是"什么都没变",
  而"什么都没变"很难被断言 —— 除非专门断言**变化**。
- **文档与实现同源漂移**：帮助文案是唯一"规格", 没人拿它和函数体对账。

## 3. 可复用轮子（不重复造）

| 需求 | 现成轮子 | 取舍 |
|---|---|---|
| AST 扫未使用参数 | `ast`（stdlib） | ✅ 15 行, 零依赖, 进测试当不变量 |
| 交互提问 | `click.prompt` / `click.confirm` | ✅ 已有依赖; 不引 rich/questionary |
| TTY 判定 | `sys.stdin.isatty()` | ✅ stdlib; 不引 `isatty` 包 |
| YAML 读取 | `yaml.safe_load`（项目已依赖） | ✅ 与 `load_context` 同族 |
| 机器产物 | `echo_status` / `write_report`（R393/R382） | ✅ token json 复用同一契约 |

**被否方案**：① 加 CI 专用 lint 规则查"未使用参数" —— mypy 已有
`--warn-unused-ignores` 但无此能力, 且 CLI 参数是 click 装饰器注入, 静态工具看不见语义;
② 用 `click` 的 `callback=` 校验 —— 治标（仍是每个选项各写一份）;③ 直接删掉死选项
（`--non-interactive`/`--quick` 在文档/生态里已被引用, 删是破坏性操作, 且它们描述的能力本身有价值）。

## 4. 任务清单

| 编号 | 项 | 内容 | 验收标准 |
|---|---|---|---|
| F1 | `token` 机器面 | `--format json` 产出 `_report_type=token_analysis`（`files` 列表, 单/多文件同形）; `--compare` 也支持 `-o`; 有 `-o` 时 stdout 空、提示走 stderr | `json.loads(stdout)` 成功; `-o` 文件可 parse |
| F2 | `eval-multi --quick` | 接 `CORE_DIMENSION_IDS`（evaluator 新增公开常量 = 声明顺序 D01-D10）; 普通对比与 `--presets` 矩阵都生效; 输出标注 quick 范围 | 明细行恰为 D01-D10; 无 quick 时行为不变 |
| F3 | 表格正确性 | `"|".join(...)` → `"".join(...)`，消除幻影列 | 每行单元格数一致（1+目标数） |
| F4 | `compile --config` | YAML 作为默认值, `--context`(JSON) 覆盖同名字段; 非映射/坏 YAML → exit 2 | `model: gpt-4o` 能翻分支; context 优先级正确 |
| F5 | `init --non-interactive` | 真开关: TTY 且未显式传参时询问模板/CI; 非 TTY/显式 flag 恒静默 | 交互流可测（monkeypatch TTY）; 回车走默认 |
| F6 | `init --ci` 承诺对齐 | 同时写 `.pre-commit-config.yaml`（复用 `_PRECOMMIT_SNIPPET` 单一真源）, 已存在不覆盖; 文案去掉 Docker | workflow + pre-commit 都存在 |
| F7 | 不变量门禁 | `test_no_unread_click_option`：任何声明未读取的 click 选项 → 红 | 全仓 0 命中 |
| F8 | 收口 | CHANGELOG/02 板/交接/CI 文档/版本/徽章/测试数 | 门禁全绿 |

### 判定口径

- **不改默认行为**：`token` 默认（cli）、`eval-multi` 不带 `--quick`、`compile` 不带
  `--config`、`init --non-interactive` 的输出逐字节同前（golden 面不回归）。
- **静默优先**：所有交互只在 `sys.stdin.isatty()` 为真时发生 —— 管道/CI/重定向
  永不提问（防挂起是硬要求, 不是偏好）。
- **配置优先级**：显式 CLI 参数 > `--context`(JSON) > `--config`(YAML) > 默认值。

## 5. 执行结果（回填）

| 项 | 终态 | 证据 |
|---|---|---|
| F1 | ✅ `token --format json`（`_report_type=token_analysis`, `files` 列表）+ `--compare` 也落盘；`-o` 时 stdout 空、提示进 stderr | `json.loads(stdout)` 通过；`-o` 文件可 parse；`--compare -o` 不再丢产物 |
| F2 | ✅ `evaluator.CORE_DIMENSION_IDS`（D01-D10）+ `--quick` 接线（普通对比与 `--presets` 矩阵） | 明细行恰为 D01-D10；无 quick 时面板不变 |
| F3 | ✅ 表头/分隔行改用 `"".join(...)` | 每行单元格数 == 1 + 目标数（测试断言 `widths == {3}`） |
| F4 | ✅ `--config`(YAML) 作默认值、`--context`(JSON) 覆盖；非映射/坏 YAML → exit 2 | `model: gpt-4o` 翻分支；context 覆盖生效；两类错误码 2 + stderr 文案 |
| F5 | ✅ `init` 真交互（TTY 才问, 显式参数不追问）；`--non-interactive`/非 TTY/管道恒静默 | 交互流（monkeypatch TTY）选 harmonyos+CI 生效；回车走默认（无模板/无 CI） |
| F6 | ✅ `--ci` 同时写 workflow + `.pre-commit-config.yaml`（同 `_PRECOMMIT_SNIPPET`, 已存在不覆盖）；文案去 Docker | 两文件存在；重复 init 不覆盖用户 pre-commit |
| F7 | ✅ `test_no_unread_click_option` 全仓扫描 | 当前 0 命中；测试本身是门禁 |
| F8 | ✅ 21 测试 / CHANGELOG / 02 板 P4-16 / 交接 / CI 文档 §9 / 版本 67.34.175 | 分块 pytest + `release_gate.py --skip 1` |

### 5.1 实施中值得记住的两点

- **死选项的测试形态**：不能断言"输出不变"（那正是缺陷症状），要断言**变化**——
  `--quick` 断言维度集合恰为 D01-D10、`--config` 断言分支翻转、`--format json`
  断言整段可 `json.loads`。
- **交互不可测 = 不可交付**：把 TTY 判定抽成 `_is_interactive()`，测试通过
  monkeypatch 走交互分支（`click.prompt` 输入由 `CliRunner(input=...)` 提供），
  而不是留下"只在真人机器上才能跑到"的分支。

