# R393 方案：机器通道 stdio 契约（P4-15）

> R390/R391/R392 连续三轮把 `lint` / `agent-lint` / `scan` 接进 CI 机器通道，
> 但**"通道接上了"≠"通道干净"**。本轮把四个命令的 stdout 契约一次性钉死：
> 用实测取证列出 6 处真实破损（不是推测），再统一到一个可测的真源。

---

## 1. 证据（全部为可复跑命令，v67.34.173 基线）

```bash
# ① sarif 无 -o：零产物 + 装饰面占满 stdout
$ prompt-cli lint -t a.md --format sarif
  Lint检查: 1/1 (100%) --------- 100%
Lint完成 | 文件: 1 | 平均分: 97.8/100 | 问题: 6 | 质量分: 78.9
成本预估 | ~6 tokens ...

# ② json + --fail-on：整段不可 parse
$ prompt-cli lint -t a.md --format json --fail-on high | python -c "import json,sys;json.load(sys.stdin)"
json.decoder.JSONDecodeError: Extra data: line 81 column 1   # ← 尾部是 "Fail-on门禁: ❌ FAIL ..."

# ③ agent-lint gitlab + --fail-on：同上
$ prompt-cli agent-lint -t CLAUDE.md --format gitlab --fail-on high | python -c "import json,sys;json.load(sys.stdin)"
Extra data: line 12 column 1                                  # ← 尾部是 "Agent门禁: ..."

# ④ mcp-lint json + --fail-on：同上（"MCP门禁: ..." 追加在 JSON 后）

# ⑤ --gate + -o：artifact 里永远没有裁决（死代码）
$ prompt-cli lint -t a.md --format json --gate -o r.json; python -c "import json;print('quality_gate' in json.load(open('r.json')))"
False

# ⑥ --format cli -o r.json：提示"报告: r.json"，文件零字节（write_report 无 cli 分支）
```

六处同一个根因：**每个命令各自维护"机器格式"元组，且裁决/提示行没有通道概念**。
R390 加 github/gitlab 时逐处改元组，`sarif` 因为"历史上只有 `-o` 才产出"一直漏在集合外。

## 2. 可复用轮子（不重复造）

| 需求 | 现成轮子 | 取舍 |
|---|---|---|
| 产物序列化 | `output_adapters` 六路（R390） | ✅ 已复用，本轮不动 |
| 格式集合 | 无（散落 6 处字面量元组） | 新建 **单一真源常量**（本仓已有同律: `NO_DECORATION` 概念来自 R360-F6） |
| 状态行分流 | 无 | 新建 `echo_status(msg, fmt)`（12 行, 纯路由） |

**被否方案**：① 每个命令各写一份 stderr 判断（正是当前漂移的来源）；
② 把裁决行统一挪进 `output_adapters`（适配器只管渲染产物，不该知道退出码语义）；
③ 机器格式下一律静默裁决（CI 日志里看不到为什么红，可诊断性下降）。

## 3. 任务清单

| 编号 | 项 | 内容 | 验收标准 |
|---|---|---|---|
| E1 | 格式集合单一真源 | `cli_helpers.MACHINE_STDOUT_FORMATS`（json/sarif/github/gitlab）+ `NO_DECORATION_FORMATS`（+summary）+ `echo_status()` | 四命令零字面量元组；单测钉集合值 |
| E2 | lint 通道补齐 | 新增 sarif stdout 分支；json/sarif/gitlab 有 `-o` 时 stdout 为空；装饰面/裁决/落盘提示按契约分流 | `lint --format sarif` 整段可 parse；`json --fail-on` 可 parse；`-o` 时 stdout 空 |
| E3 | gate 裁决进 artifact | `quality_gate` 在落盘**之后** mutate = 死代码 → 重写 artifact（json/yaml/markdown/csv/cli） | `--gate -o r.json` 里 `quality_gate.verdict` 可读 |
| E4 | cli `-o` 虚标修复 | `--format cli -o` 此前零字节仍提示成功 → 统一写结构化 JSON | 文件存在且可 parse |
| E5 | agent-lint / mcp-lint / scan 对齐 | 落盘提示与门禁行进 stderr；`-o` 时 stdout 空 | 三命令同类断言 |
| E6 | 文档/板行/收口 | CI 文档 §9 stdio 契约表；02 板 P4-15；R392 §4.1 错误推测勘误 | 门禁全绿、测试数不降 |

### 判定口径（防漂移）

- **只动通道，不动裁决**：退出码、finding 面、Risk/Quality 评分零变化。
- **cli 面零变化**：`lint`/`agent-lint`/`mcp-lint` 的人类可读输出逐字节不变
  （golden `r382_cli_stdout.txt` 仍绿）。
- **summary 面零变化**：digest 首行三要素已含退出码，裁决行继续抑制（R235 契约）。
- **github 面例外**：注解本体就是 stdout 的产物，`-o` 只是留档副本（主通道不移）。

## 4. 风险与对策

| 风险 | 对策 |
|---|---|
| 下游脚本 grep `报告:` 于 stdout | 只影响机器格式；cli 面不变。CI 文档 §9 明示新契约 |
| `--format json -o` 不再回显 stdout | 语义从"两处出现"收敛为"落盘=文件、管道=stdout"；R360 纯度测试仍绿 |
| gate 重写 artifact 造成双写 | 仅在 gate 启用且 `-o` 时发生一次，内容为追加 `quality_gate` |
| 误把 artifact 分支写成 `elif gate:` | 已发现并修正（独立 `if` + 注释钉住）；测试覆盖 gate 与 artifact 组合 |

## 5. 执行结果（回填）

| 项 | 终态 | 证据 |
|---|---|---|
| E1 | ✅ `MACHINE_STDOUT_FORMATS` / `NO_DECORATION_FORMATS` / `echo_status()`（cli_helpers），四命令零字面量元组 | 集合值单测 + 路由单测（机器→stderr、summary→抑制、cli→stdout） |
| E2 | ✅ lint 新增 sarif stdout 分支；json/sarif/gitlab 有 `-o` 时 stdout 空；装饰/裁决/落盘提示按契约分流 | `lint --format sarif` 整段可 parse 且无 `Lint完成`/`成本预估`；`json --fail-on` 可 parse |
| E3 | ✅ gate 裁决在落盘后重写 artifact（json/yaml/markdown/csv/cli） | `--gate -o r.json` 中 `quality_gate.verdict == "fail"` |
| E4 | ✅ `--format cli -o` 写结构化 JSON（此前零字节） | 文件存在且 `_report_type == "lint"` |
| E5 | ✅ agent-lint / mcp-lint / scan 同口径 | 三命令 `-o` 时 stdout 空、门禁行在 stderr、github 注解仍在 stdout |
| E6 | ✅ CI 文档 §9、02 板 P4-15、R392 §4.1 勘误、21 测试、版本 67.34.174 | 分块 pytest + `release_gate.py --skip 1` |

### 5.1 实施中发现的补充事实

- **`if` vs `elif` 陷阱**：改造 artifact 分支时一度写成 `elif fmt == "sarif"`，
  与上方 `if gate:` 形成 elif 链 —— gate 为 False 时逻辑等价（elif 会继续求值），
  但 gate 为 True 时靠 `sys.exit` 兜底；一旦有人让 gate 分支不退出，所有 artifact
  分支会被静默跳过。已改回独立 `if` 并加注释钉住。
- **cli `-o` 双写**：early 落盘块与末尾 `else` 分支对 json 重复落盘/重复提示（R393
  前即存在），删除末尾重复分支后提示只剩一次。
- **`mcp-lint` 的 JSON 是单一真源**：改为先序列化一次 `_mcp_payload`，
  stdout（无 `-o`）与落盘共用同一字符串，避免两处 dumps 漂移。

