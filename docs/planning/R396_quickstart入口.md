# R396 方案：`quickstart` —— 把「只能 import 的向导」接成 CLI（P4-17）

> R394 的交接留了一句候选：「`onboarding.run_onboarding` 三步向导**没有 CLI 入口**」。
> 本轮先取证再动手 —— 结论比预想更刺眼：这个向导的**唯一调用者是测试**。

---

## 1. 证据（v67.34.175 基线，可复跑）

```bash
$ grep -rn "run_onboarding" --include=*.py src/
src/ai_prompt_toolkit/onboarding/__init__.py:103:def run_onboarding(...):   # 只有定义

$ grep -rn "run_onboarding" --include=*.py tests/
tests/test_onboarding.py:10: run_onboarding(str(tmp_path), non_interactive=True)  # 唯一调用者

$ python -m ai_prompt_toolkit --help | grep -iE "quickstart|onboard"
（无输出）
```

向导本身是完整的（实测 `run_onboarding("demo")` → `steps_completed=3`、建 6 个文件、
编译成功、`lint_findings=17`、`scan_findings=1`），还带：

- 逐步骤进度框（`_print_step`）与完成提示（`_print_complete`）；
- 失败定位（每个 step 记 `stepN=ok|error` + `errors[]`，失败即早退）；
- 幂等（`_init_project` 跳过已存在文件，用户改动不会被覆盖）。

**它缺的只是"接线"**：参数解析、输出通道、退出码。这是典型的"能力已存在但不可达"
—— 比"功能缺失"更浪费，因为成本已经付过了。

## 2. 可复用轮子（不重复造）

| 需求 | 现成轮子 | 取舍 |
|---|---|---|
| 三步引导逻辑 | `ai_prompt_toolkit.onboarding.run_onboarding`（已存在） | ✅ **零复制**，本命令只做接线 |
| 输出通道契约 | R393 `MACHINE_STDOUT_FORMATS` 思路 | ✅ json 面只放产物（向导 `print` 必须抑制） |
| JSON 序列化 | `json.dumps(ensure_ascii=False, indent=2)` | ✅ 与 `token --format json` 同形（`_report_type`） |
| CLI 注册 | `@main.command` + `cli_core` 命令簇 import | ✅ 与现有 68 条命令同机制 |

**被否方案**：① 在 `init` 上加 `--onboard` —— `init` 语义是"建配置"，onboarding 是
"跑一遍完整旅程（编译+检查）"，混在一个命令里会让 `init` 变成两种东西；
② 复制一份三步骤代码进 CLI —— 正是本项目一直在消灭的重复；
③ 只写入 README 让用户 `python -c "from ai_prompt_toolkit.onboarding import ..."` ——
不可接受（等于承认没有产品面）。

## 3. 任务清单

| 编号 | 项 | 内容 | 验收标准 |
|---|---|---|---|
| G1 | `quickstart` 命令 | `-t/--target`、`--non-interactive`、`--json`；调用 `run_onboarding` 零复制 | 三步全跑通、文件落盘 |
| G2 | 机器面 | `--json` → stdout 只有 JSON（`_report_type=quickstart` + version/target/step 状态/发现数）；向导 print 抑制 | `json.loads(stdout)` 成功、stderr 空 |
| G3 | 人读面 | 逐步框 + 结尾摘要（步骤数/新文件/Lint/扫描） | `引导摘要 | 步骤 3/3` 可断言 |
| G4 | 失败面 | 步骤失败 → exit 2 + `errors` 逐条（stderr/JSON 各按通道）；目标不可写 → 一行错误而非 traceback | 注入 `_compile_hello` 失败 → exit 2；目标是文件 → exit 2 无 Traceback |
| G5 | 幂等 | 复跑不覆盖用户改动 | 第二次 `新文件 0` + 用户追加内容仍在 |
| G6 | 公开面 | README/en/ja 快速开始加一行；Roadmap P1-08 由 ⬜ 改 ✅（此前后者只是"init 模板包"） | 三语一致、无夸大（写明三步做什么） |
| G7 | 收口 | 板 P4-17 / CHANGELOG / 交接 / 版本 / 徽章 / 测试数 | 门禁全绿 |

### 判定口径

- **不复制向导逻辑**：`run_onboarding` 是唯一真源；本命令内不出现第二步/第三步的编排。
- **失败不算发现**：lint/scan 有 finding 是空模板的正常状态 → 退出码 0；只有 step
  失败才非 0（否则 quickstart 永远"失败"，新用户第一眼就红）。
- **幂等优先**：复跑只补缺，不重写；`--json` 的 `files_created=0` 即是证据。

## 4. 执行结果（回填）

| 项 | 终态 | 证据 |
|---|---|---|
| G1 | ✅ `quickstart`（`onboard_commands.py`）| 三步跑通、6 文件 |
| G2 | ✅ `--json` 纯产物 | `json.loads` 通过、`stderr == ""` |
| G3 | ✅ 摘要行 | `引导摘要 | 步骤 3/3` |
| G4 | ✅ exit 2 + 定位 | 注入失败/目标是文件两路断言 |
| G5 | ✅ 幂等 | `新文件 0` + 用户改动保留 |
| G6 | ✅ 三语 README + P1-08 状态 | 见提交 |
| G7 | ✅ 11 测试 + 文档 + 版本 | 分块 pytest + 门禁 |
