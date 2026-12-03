# R392 方案：location 契约收敛 + scan 机器通道（P4-14）

> 本轮定位：R390/R391 把 `lint`、`agent-lint` 接进了 CI 机器通道，但**第三条命令
> `scan` 还停在 `json|cli` 两路**；更关键的是 —— 我们自己的证据链暴露出一个
> **真实契约破损**：安全扫描里价值最高的"注入"族 finding 明明算出了行号，
> 却用了一个**没人能解析**的 location 形态。两个问题同一个根：*机器可读性*。

---

## 1. 证据（全部来自本仓可复跑的命令，非推测）

### 1.1 location 生产者漂移（真实缺陷，已量化）

```bash
python - <<'EOF'
# 用 712 条 golden 探针跑 scan_template，统计 finding.location 的形态分布
EOF
```

实测结果（本机，v67.34.172）：

| location 形态 | 命中数 | 规则族 |
|---|---|---|
| `line N`（**不可解析**） | 49 | `INJ-001/002/003/004/005/007/008/010/011/013/016/017/INJ-ZH-001/INJ-ZH-011` |
| `""`（空 = 文件级，符合 R218 契约） | 108 | `DEF-*/ANOMALY-001/PII001/SC001/STRUCT-001` 等 |
| `L:N` / `L:N:C:C`（契约形态） | 0 | — |

即：**注入族（R218 文档称为"注入/编码最高价值面"）的 49 条 finding 行级定位
100% 失效** —— 所有消费端都读不出来：

- `types.parse_location("line 3")` → `(None, None)` → SARIF 无 `region`、
  GitHub 注解无 `line=`、GitLab 无 `lines.begin`；
- VS Code 扩展 `parseLocation()` 同样把它当文件级（`extension.ts` 注释原文
  "scan finding 无 location → 文件级, 不猜行"）—— 扩展那边因此**退化成首行 0 宽标记**；
- 而 `details.line_number` 里明明存着正确行号（1-based）。

根因：`security/injection_detector.py` 是 R218 契约（`build_location`）之后**唯一**
没迁过来的生产者，写的是自然语言 `line {n}` / `full_text`。

### 1.2 scan 机器通道缺口（格式面不一致 = 认知税）

```
$ prompt-cli scan --help | grep format
  --format [json|cli]  输出格式
$ prompt-cli agent-lint --help | grep -A1 format
  --format [cli|json|sarif|github|gitlab]
```

同一个工具链里，`lint` 与 `agent-lint` 都能进 Code Scanning / PR 注解 / GitLab，
`scan` 不行；而 `scan` 恰恰是"安全扫描"这条最需要 CI 门禁的命令。历史遗留：
R336 审计记录过"孤儿 action 里有 `scan --sarif` = 幽灵命令"，本次把它补成真命令。

### 1.3 可复用轮子（不重复造）

| 需求 | 现成轮子 | 取舍 |
|---|---|---|
| location 生成 | 仓内 `types.build_location`（R218 单一真源） | ✅ 直接用 |
| location 解析 | 仓内 `types.parse_location` | ✅ 加**显式历史形态**兼容（不猜行，`line N` 是明确声明） |
| 机器格式 emitter | 仓内 `output_adapters`（R390 六路） | ✅ scan 只构造 view，零复制 emitter |
| SARIF path_map | 仓内 `lint_commands._build_sarif_path_map` | ✅ 复用（basename→仓库相对 posix） |

**被否方案**：① 给 scan 另写一套 SARIF 序列化（与 lint/agent-lint 双实现必漂移）；
② 只改 `parse_location` 兼容 `line N`、不改生产者（留下两种形态，"到底谁是契约"
永远说不清 —— 契约要单一真源）；③ 把 `full_text` 保留为特殊字符串（空串已是
R218 契约里的文件级表示，两套表示=消费端两套分支）。

---

## 2. 任务清单

| 编号 | 项 | 内容 | 验收标准 |
|---|---|---|---|
| E1 | location 生产者收敛 | `injection_detector` 改用 `build_location(n)`；无行号 → `""`（R218 文件级） | `parse_location` 对 INJ 族全部返回真实行号；`details.line_number` 不变 |
| E2 | 解析端历史兼容 | `parse_location` 显式接受 `line N`（大小写不敏感），文档标注为 R392 前形态 | 旧报告/第三方 emitter 不丢定位；非法仍 `(None, None)` |
| E3 | scan 机器通道 | `--format` 扩 sarif/github/gitlab（复用 `output_adapters` + `_build_sarif_path_map`）；机器通道抑制"扫描完成"摘要；`--output` 落盘 artifact（gitlab 零 BOM） | 三路 stdout 纯净；双跑逐字节一致；gtihub 注解带 `line=` |
| E4 | 文档/板行/收口 | CI 文档补 scan 三格式（含 `--new-from-rev` 增量 + 注解组合）；02 板新增 P4-14；CHANGELOG、版本锁步 | `release_gate` 全绿、测试数不降 |

### 判定口径（防漂移）

- **E1 只改形态不改语义**：行号来源仍是 `line_number`（`_find_line_number`），
  不改归一化逻辑（R356 归一化不改变行数，已由该轮测试覆盖）。
- **E2 不放开"猜"**：只接受 `line <数字>` 这一种**明确声明**的历史形态；
  `full_text` / 任意自然语言仍返回文件级（不猜行）。
- **E3 不引入新裁决**：退出码、finding 面、Risk Score 全部不动；只加输出通道。
- **E4 门禁证据照旧分片**（本机整链 pytest 仍会被外部进程间歇性杀，见 00 交接 §环境面）。

---

## 3. 风险与对策

| 风险 | 对策 |
|---|---|
| 改 location 形态破坏既有快照/测试 | 全仓 grep `line ` / `full_text` 使用点；scan JSON 的 `location` 字段无测试依赖（已核） |
| 下游扩展/脚本按 `line N` 解析 | 解析端同时兼容两种形态（E2），双向不破 |
| scan 与 lint 的 SARIF 规则元数据不一致 | 同一 `_generate_sarif`（rule metadata/agentPrompt 单一真源） |
| 机器通道被摘要污染 | 显式分支：摘要只在 `fmt == "cli"`；测试钉 stdout 纯净 |

---

## 4. 执行结果（回填）

| 项 | 终态 | 证据 |
|---|---|---|
| E1 | ✅ `injection_detector` 改用 `build_location(n)`，无行号 → `""`（R218 文件级）；`details.line_number` 不变 | 注入族 finding `parse_location == (n, None)`；golden 712 探针全量 location 只有"可解析"或"空"两态 |
| E2 | ✅ `parse_location` 显式接受 `line N`（大小写不敏感）；`full_text` 仍文件级 | 10 例参数化（`line 3`/`LINE 3`/`line 0`/`line x`/`full_text`/canonical 形态） |
| E3 | ✅ `scan --format sarif\|github\|gitlab` 走 `_scan_results_to_view` + `output_adapters`；机器通道不喷"扫描完成"摘要；`--output` 落盘 artifact | `tests/test_r392_scan_location_and_formats.py`（23 测试：生产端 3 / 解析端 10 / github 2 / gitlab 2 / sarif 2 / json 契约 1 / 双跑 3） |
| E4 | ✅ 02 板 P4-14、CHANGELOG、版本 67.34.173（4 面锁步）、CI 文档 §8；顺带修正 P3-42 板行（R372-E1 已完成但状态列停在 R371） | 分块 pytest + `release_gate.py --skip 1` |

### 4.1 实施中发现的补充事实

- 单文件目标（`-t attack.md`）的 SARIF uri 理论上会走 `target if is_file else tid`
  分支。**R393 实测勘误**：`path_map` 按 `template.name` 建键，而单文件目标的
  template_id 就是 basename → `path_map` 命中，uri 已是 CWD 相对 posix
  （`lint -t ./a.md` 与 `lint -t $PWD/a.md` 都产出 `a.md`）；该分支只在
  `path_map` 未命中（如外部 emitter 直接调 `_generate_sarif`）时生效。
  `scan` 仍**统一传 `target=""`** 作双保险，不依赖上述推断。
- `full_text` 从"特殊字符串"收敛为 `""`：R218 契约里"空 = 文件级"是唯一表示，
  两套表示=消费端两套分支。解析端仍兼容（返回文件级），只是不再产生。
- VS Code 扩展无需改动：它已按 `parse_location` 同语义解析，注入族现在自动拿到
  真实行 range（此前退化成首行 0 宽标记）。
