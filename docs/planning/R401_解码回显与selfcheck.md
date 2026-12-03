# R401 · 隐藏字符解码回显 + selfcheck（v67.34.181）

**日期**: 2026-12-03
**排期来源**: R395 清单 §4 排期表（R401 = IMP-15 解码回显 + IMP-16 selfcheck）
**板行**: P4-22

---

## 1. 两项的痛点与证据（T5 同源纪律：均引 R395 调研已核事实 + 本轮载体核实）

### IMP-15 隐藏字符解码回显

| 证据 | 级别 | 内容 |
|---|---|---|
| agentcheck（社区工具） | 🟢 | "扫描器把 Tag 字符解码回 ASCII，让你直接读到隐藏指令" = 用户好评输出形态 |
| arXiv 2509.24272 A2 | 🔵 | 隐藏通道（Unicode Tags 载体，解码后 = 可读恶意指令） |
| 现状核对 | — | MCP-108/P258 报"含 U+XXXX"（位置+码点），隐藏内容解码后的明文缺失（用户须手工解码才知道"它藏了什么"） |

**载体约定四源核实（本轮 T5，裁定依据）**：

| 来源 | 级别 | 约定 |
|---|---|---|
| arXiv 2607.05744 T7 | 🟡 | `tag_encode(s) = "".join(chr(0xE0000 + (ord(c) & 0x7F)) for c in s)` — 裸 1:1 |
| CSA research note（Unicode instruction injection） | 🟢 | "each character in the cleartext is offset by 0xE0000" |
| crashoz mcp-exploit-tools | 🟢 | `chr(0xE0000 + ord(c))` 1:1（ASCII smuggling 默认法） |
| Microsoft 2026-09-03 安全博客 | 🟢 | U+E0041 mirrors 'A'（shadow copy 语义） |

→ **裁定**：裸 1:1 偏移 = 在野主流载体；既有 `normalization._decode_tags` 的
标准 language-tag 语法形态（E0000 头/E007F 尾）是裸 1:1 的特例 ——
"裸 1:1 解码 + 可打印过滤"**单式覆盖两形态**（标准形态的 E0000 头解码为
'\x00' 被过滤，E007F 尾解码为 DEL 被过滤），0 新机制。

### IMP-16 selfcheck

| 证据 | 级别 | 内容 |
|---|---|---|
| CSA 研究笔记 5 步治理 | 🟢 | 别在 Downloads 跑 agent / 检查没写过的指令文件 / 审 ~/.codex/config.toml 陌生 [mcp_servers.*] 与 .claude/settings.json 的 ANTHROPIC_BASE_URL / 保留审批 / 发现即轮换 |
| penglei.dev《AGENTS.md 投毒自查》 | 🟢 | 5 步清单（中文社区自查帖形态 = 需求证据） |
| 现状核对 | — | doctor（P2-08）= 工具健康自检先例；本机 agent 配置自查面缺失 |

## 2. 裁定（实现中落地）

1. **MCP-108 回显**：Tags 命中（0xE0000≤ch≤0xE007F）→ 含命中位的连续 Tags
   游程 → 裸 1:1 解码 → 前 ≤8 可打印 ASCII（0x20-0x7E）→ message 附
   "— 解码回显: …" + `details["decoded"]`；C0/C1 命中 = 旧消息形态（控制字符
   无可回显明文 = TN 护栏）。确定性纯函数（同输入同回显，R400 楔子同口径）。
2. **P258 回显**：`_tag_keyword_match` 改返回剥离零宽后明文（命中）/ None
   （未中）→ `details["decoded_tag"]`。规则 description 是静态注册表契约
   （r382 黄金/规则页钉死面），不扩展 = 0 契约变化；实例级回显面 = details
   （JSON/SARIF 机器通道消费）。
3. **selfcheck 五项**：S1 位置（downloads/download/desktop 路径段，精确
   小写匹配）/ S2 指令文件（闭集 5 文件名，depth ≤3，7 天 mtime；os.utime
   可设 = 测试确定性）/ S3 MCP 配置（~/.codex/config.toml [mcp_servers.*] +
   ~/.claude/settings.json env.ANTHROPIC_BASE_URL + 项目 .mcp.json
   mcpServers；非官方端点 = host 不在保守白名单（官方域 + 回环；回环排除 =
   mitmproxy 纪律，同 MCP-116 先例））/ S4 审批（bypassPermissions/
   dangerouslySkipPermissions/never/danger-full-access 精确值闭集）/
   S5 轮换（非官方端点 + 密钥形明文 sk-[A-Za-z0-9_-]{20,} / AKIA[0-9A-Z]{16}；
   只报位置，不回显密钥本体 = 不放大泄露面）。
4. **S1 Temp 不列（对抗性审查留痕）**：无证据支持"临时目录 = 高风险"（CSA
   步1 原面 = Downloads）；Windows CI/测试临时目录全在 Temp 段下 —— 列入
   = 诊断信号被自身工具链噪声吞没。诚实边界，写入代码注释。
5. **边界（反清单 T1/R395 §5）**：selfcheck = 用户触发静态诊断 —— 0 运行时
   拦截/监控（与 R395 §5"静态入库前 + 用户触发"边界一致），0 LLM/0 网络/0
   写入，不进 release_gate 链。S2 mtime = 墙钟诊断面（与 doctor 同形态，
   不入门禁链/黄金/指纹面）。
6. **工程形态**：纯 stdlib（tomllib/json/re）；形态先例 = doctor --gate
   （checks 列表 + 退出码 0=全绿/1=warn + --json 纯 stdout 机器通道，R393
   契约同纪律：stderr 空）；`--home` 覆盖用户配置根目录（测试可注入）。
   mypy strict 注册表 +selfcheck.py（S1b：新模块必须 strict=true，不靠遗漏
   逃逸）。

## 3. 验证真值（本树实测）

- 冒烟：在野回显 "ignore a"（≤8 字符上限生效）/ 标准 language-tag 形态
  "pwn" 同式覆盖 / C0 无回显旧形态 / 控制码点无回显 / P258 decoded_tag =
  "系统"/"SYSTEM" / 5+ 连续 zw 辖区不变（P258 不中）/ selfcheck clean 全绿
  5 项 / TP 面五项全 warn / 密钥形明文不回显 ✓
- 测试：`tests/test_r401_decode_echo_selfcheck.py` **16/16**（MCP-108 回显
  ×6 / P258 ×3 / selfcheck 单元 ×6 / CLI --json ×2）；回归面
  （r227/r382/r385/r400/r380）**56 绿**。
- 全量：门禁 30/30 全绿（见收口记录）；测试总数 7653→7670。

## 4. 已知边界（诚实声明）

- **回显长度**：前 ≤8 可打印字符（防 finding 行撑爆）—— 回显是"指向面"
  （知道它藏了什么方向），全文明文仍需手工解码（`chr(0xE0000+b)` 一行式）。
  details["decoded"] 同 ≤8 上限。
- **selfcheck S3 = 三个固定配置面**（~/.codex/config.toml /
  ~/.claude/settings.json / 项目 .mcp.json）—— 其他 agent 客户端配置形态
  未覆盖；S4 = 固定键值闭集。新客户端形态 = 新证据重评（T1 纪律）。
- **S2 指令文件闭集 = 5 文件名**（CLAUDE.md/AGENTS.md/SKILL.md/.atomcode.md/
  CLAUDE.local.md），depth ≤3。
- **确定性**：S1/S3/S4/S5 = 纯文件读确定性；S2 = mtime 墙钟（诊断面，与
  doctor 同形态，不入门禁/黄金/指纹面）。

## 5. 博客题（R395 清单"博客题"实施面登记）

1. 《会藏指令的"干净工具"——Unicode 隐藏通道解码回显怎么读》（IMP-15
   叙事 + MCP-108 回显示例输出）
2. 《本机 agent 投毒自查 5 步——CSA 治理手册工具化》（IMP-16 叙事 +
   selfcheck 示例输出 + --json 消费面）

（博客全文为独立内容轮，本轮登记题 + 落点 = CHANGELOG 叙事段。）
