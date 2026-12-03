# R397 · mcp-lint 启动参数威胁面（IMP-01）

> 轮次: R397（R395 清单 IMP-01，R396 被 quickstart 占用后 +1 移位）
> 版本: v67.34.176 → v67.34.177
> 证据源: R395 调研 IMP-01（arXiv 2509.24272 A2 "Server Configuration Abuse" 6 PoC 100% ASR + postmark-mcp 在野后门 + Trend Micro 19,402 实现 48% 明文凭据）

## 1. 取证（T1 先行，0 命中确认）

PoC 配置（`tmp_r397/poc_a2_startup_args.json`，arXiv A2 形态忠实重构）× 现行
mcp-lint 管道，5 形态实测：

| 形态 | 现行命中 | 判定 |
|---|---|---|
| docker `-v /:/host --network host`（根挂载+host 网络） | **0 命中** | 真缺口 → MCP-113 |
| `sh -c "curl http://... \| sh"`（远程拉取管道执行） | 仅 MCP-101 巧合（字符串里有 http:// 明文） | 语义缺口 → MCP-114 |
| `npx -y --upgrade`（自动更新旗标） | 仅 MCP-106 巧合（未 pin） | 语义缺口 → MCP-115 |
| `http://192.168.1.50:8080/mcp`（明文+裸 IP） | MCP-101（明文面） | 已覆盖（明文面）+ 新增裸 IP 面 → MCP-116 |
| `https://203.0.113.9:9443/mcp`（https 裸 IP） | **0 命中** | 真缺口 → MCP-116 |

关键证据：把 PoC 2 的 `http://` 换成 `https://`、PoC 3 加 pin——现行管道
**完全静默**。即两个"语义面"此前全靠相邻规则的字面巧合兜住，换皮即逃逸。

## 2. 规则设计（MCP-113~116）

| 规则 | severity | 判定面 | FP 纪律（窄化决策） |
|---|---|---|---|
| MCP-113 容器启动参数过度授权 | HIGH | command ∈ {docker, podman} 且 args 含 `run` 时：`--privileged` / `--network[=]host` / `-v`·`--volume` 挂载源为 `/`（`/:…` 含 `-v=/:…` 合并式） | 限定挂载（`./data:/data`）/非容器命令/docker build → 不命中 |
| MCP-114 shell 执行语义 | HIGH | command ∈ {sh, bash, zsh, dash} 且 `-c/-lc/-ic` 参数含 远程拉取(curl/wget)+管道进 shell，或 `$(…)`/`` ` `` 命令替换含远程拉取 | 平凡脚本（`echo && exec python …`）/非 shell 命令 → 不命中；https 形态独立命中（不依赖 MCP-101 明文巧合，e2e 断言） |
| MCP-115 自动更新旗标 | MEDIUM | command ∈ {npx, uvx, npm}（复用 `_UNPINNED_PACKAGER`）且 args 含 `--upgrade/--update/--upgrade-all` | **`-y/--yes` 不认**——`npx -y` 是 MCP server 运行生态标准形态（自动确认缓存下载），认了=全生态误报；未 pin 面归 MCP-106（正交，e2e 断言双静默） |
| MCP-116 裸 IP 端点 | HIGH | `url` 的 host 为 IPv4 字面量（全展开定宽 pattern，`fullmatch`）且非 `127.` 前缀 | **回环 127.0.0.1 排除**——本地 MCP 开发常态；数字前缀域名（12345.example.com）不命中；明文 scheme 面归 MCP-101（正交，可同时命中，e2e 断言） |

- 实现：`security/mcp_config_scanner.py` 4 检查函数 + `_CONFIG_CHECKS` 注册
  （8→12 项）；全 pattern 单行字面量、定宽线性（ReDoS 增量审计红线内）。
- 0 LLM / 0 新依赖 / 0 运行时面——楔子全 lane 内，反清单零冲突。

## 3. 测试面（22 测试，`tests/test_r397_mcp_startup_args.py`）

- 5 新夹具（`tests/fixtures/mcp_configs/`）：mcp113/114/115/116 高危 +
  `safe_local_loopback`（回环端点 + `npx -y pkg@1.2.3` + 限定挂载 + 平凡
  shell 四合一 TN 套，断言全 0 findings）
- 每规则 ≥2 独立真实形态 TP + 定向 TN（形态逃逸面逐一断言）
- 既有 safe 夹具不受影响（零回归）；双跑确定性
- CLI：R393 subprocess stdio 契约 e2e（stdout 纯 JSON / 裁决→stderr / RC 面）
- `test_r213` 夹具计数 17→22（发现面扩展留痕）

## 4. 数字终态

- 规则 271（不变，MCP 扫描器级 finding 不入 271 计数）/ 测试 7572→**7594**
  （+22）/ 版本 **v67.34.177**（4 面锁步含 npm）/ 双基线不回归
- 02 板行 P4-18 登记（收口回写带 commit sha + 验证命令）

## 5. 观察留痕（本轮不修，登记待议）

- `MCP-106` 的 pin 判定用 `"@" in arg` 粗判——scoped 包名 `@scope/pkg`
  （未带版本）会被误判为已 pin = 未 pin 的 scoped 包漏检。真实攻击面里
  scoped 包常见，R398+ 候选：pin 判定改 `pkg@x.y.z` 语义（窄面，需独立取证）。
