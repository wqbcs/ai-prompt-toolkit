"""R360-N2/F5: CLI_AUTO_FIX_RULES 单一真源 + 引擎集真实性钉死（P3-41 落地）。

语义模型（机器实测, 2026-11-02, R364 口径）:
  - CLI_AUTO_FIX_RULES(116) = if 链 6 显式 + 追加表 108 + 回落安全子集 2
    = `prompt-cli lint --fix` 默认自动应用集(R359 选项 A 安全护栏收敛)。
  - AUTO_FIXABLE_RULES(73) = Fixer 引擎真实分派集(LSP Quick Fix/显式修复模式)。
    R360-F5 收窄 198→73: 125 条无分派分支(P131-175 走 CLI 追加/P176-P255
    全路径无实现=历史虚标)移出; 不变量=集合⊆_apply_fix 分派(声明⊆实现)。
  - 两集关系: 交集 6; CLI 专属 110; 引擎专属 67; 合计可修 183。

增删 if 链/追加表/引擎集 → 本文件计数红 = 强制同步声明面(README/LSP/MCP/
rule_explainer), 防"声明 198 实际 73"族虚标回潮。
"""

from __future__ import annotations

import re

from ai_prompt_toolkit.linter.fixer import AUTO_FIXABLE_RULES
from ai_prompt_toolkit.linter.linter import (
    _AUTO_APPEND_FIXES,
    _EXPLICIT_FIX_RULES,
    _SAFE_FALLBACK_RULES,
    CLI_AUTO_FIX_RULES,
    PromptLinter,
)
from ai_prompt_toolkit.types import Finding, Severity


def _finding(rule_id: str) -> Finding:
    return Finding(rule_id=rule_id, severity=Severity.MEDIUM, description="t")


class TestSetComposition:
    def test_counts_pinned(self):
        """集合基数钉死——变更任一来源必红。"""
        assert len(_EXPLICIT_FIX_RULES) == 6
        # R361 首族 45→47 + R362 二族 47→49 + R363 三族 49→53(4/5 过)
        # + R364 四族 53→56(3/5 过)
        # + R365 五族 56→61(5/5 过) + R366 六族 61→66(5/5 过)
        assert len(_AUTO_APPEND_FIXES) == 108
        assert len(_SAFE_FALLBACK_RULES) == 2
        assert len(CLI_AUTO_FIX_RULES) == 116
        assert len(AUTO_FIXABLE_RULES) == 73

    def test_membership_spot(self):
        """代表性成员/非成员。"""
        for rid in ("P005", "P006", "P016", "P025", "P026", "P029", "P131", "P175", "P258", "P260"):
            assert rid in CLI_AUTO_FIX_RULES, rid
        for rid in ("P001", "P048", "P072", "P080", "P100", "P120"):
            assert rid not in CLI_AUTO_FIX_RULES, rid
        # R360-F5: 引擎集收窄后, P131-175(CLI 追加承载)/P176-P255(无实现)不得回潮
        for rid in ("P131", "P145", "P175", "P176", "P200", "P230", "P255"):
            assert rid not in AUTO_FIXABLE_RULES, rid

    def test_cli_engine_relationship_documented(self):
        """两集关系钉死: 交集 6 / CLI 专属 110 / 引擎专属 67 / 合计 183。

        P026/P029+追加族 47 是 CLI 修复路径(引擎未实现)——登记事实(非缺陷,
        引擎扩面需 fixer 实现, R360 不抢跑)。若未来引擎补齐, 本测试红=
        强制复核声明面"引擎专属"文案。
        """
        cli = set(CLI_AUTO_FIX_RULES)
        eng = set(AUTO_FIXABLE_RULES)
        assert len(cli & eng) == 6
        assert len(cli - eng) == 110
        assert len(eng - cli) == 67
        assert len(cli | eng) == 183

    def test_engine_set_has_real_dispatch(self):
        """R360-F5 核心不变量: 引擎集成员必须全体有 _apply_fix 分派分支。

        收窄前 198 集含 125 条无分派(引擎 no-op 静默)——本测试把
        "声明⊆实现"变成机器护栏: 新增引擎规则不入分派 → 红;
        分派分支删除而集合忘收窄 → 红。
        """
        import inspect

        from ai_prompt_toolkit.linter import fixer

        body = inspect.getsource(fixer.Fixer._apply_fix)
        covered = set(re.findall(r'rule_id == "(P\d+)"', body))
        for tup in re.findall(r"rule_id in \(([^)]+)\)", body):
            covered |= set(re.findall(r'"(P\d+)"', tup))
        missing = set(AUTO_FIXABLE_RULES) - covered
        assert not missing, f"引擎集成员无 _apply_fix 分派(虚标回潮): {sorted(missing)}"


class TestActionConsistency:
    """集合成员与 _get_fix_action 行为一致(无条件修复面全有 action)。"""

    def test_unconditional_rules_have_actions(self):
        """追加表 108 + 无条件显式 3(P025/P026/P029) 任意文本必有 FixAction。"""
        linter = PromptLinter()
        unconditional = set(_AUTO_APPEND_FIXES) | {"P025", "P026", "P029"}
        assert len(unconditional) == 111
        for rid in sorted(unconditional):
            action = linter._get_fix_action(_finding(rid), "任意文本")
            assert action is not None, f"{rid} 应有无条件 FixAction"
            assert action.rule_id == rid

    def test_conditional_rules_gated(self):
        """P005(短文本)/P016(歧义词)/P006(敏感信息) 干净文本无 action=不误修。"""
        linter = PromptLinter()
        clean = "这是一段足够长的正常提示词内容, 不含歧义词也不含敏感信息, 长度超过五十字符以满足条件。" * 2
        assert linter._get_fix_action(_finding("P005"), clean) is None
        assert linter._get_fix_action(_finding("P016"), clean) is None
        assert linter._get_fix_action(_finding("P006"), clean) is None

    def test_safe_fallback_in_engine(self):
        """回落安全子集必须在引擎 198 集内(回落路径 _FIXER._apply_fix 的前提)。"""
        assert set(AUTO_FIXABLE_RULES) >= _SAFE_FALLBACK_RULES


class TestP183P185Autofix:
    """R361/R362(P3-42 族推进): 追加修复三判据机器钉死。

    T1 取证(单规则隔离): P183/P185(首族)+P187/P188(第二族)清除+零级联;
    拒绝留痕: P181(级联 P156/157)/P182(pattern 不匹配+RAG 族)/P184(级联
    P219)/P186(级联 P042)/P189(级联 P084)/P190(级联 P048+P124)=不合入。
    """

    _CASES = {
        "P183": "开发环境用 gpt-4, 测试环境用 gpt-3.5, 请注意区分。",
        "P185": "新版本下周上线发布, 请准备好公告文案。",
        "P187": "通过 napi 调用原生模块处理计算。",
        "P188": "需要文件访问权限读取本地缓存文件。",
        "P191": "你是一个 Agent, 可以执行文件操作和搜索。",
        "P192": "Agent 调用 weather 工具获取实时数据。",
        "P194": "多Agent 协作, 主 Agent 协调子 Agent 通信完成任务。",
        "P195": "Agent 记忆用户偏好, 长期记忆跨会话存储。",
        "P196": "调用模型进行推理, 返回结果给用户",
        "P197": "调用模型进行推理, 返回结果给用户",
        "P200": "输出采用流式 stream 逐 token 返回给用户",
        "P201": "系统收集用户数据并存储到数据库, 用于改进服务。",
        "P202": "系统收集用户数据并存储到数据库, 用于改进服务。",
        "P203": "生成营销文案并展示给终端用户。",
        "P204": "使用模型预测用户偏好并推荐内容。",
        "P205": "系统收集用户数据并存储到数据库, 用于改进服务。",
        "P206": "系统使用RAG检索知识库内容并生成回答。",
        "P207": "系统使用RAG检索知识库内容并生成回答。",
        "P208": "系统使用RAG检索知识库内容并生成回答。",
        "P209": "系统使用RAG检索知识库内容并生成回答。",
        "P210": "使用 embedding 模型将文档向量化入库。",
        "P211": "页面用 ForEach 渲染长列表数据。",
        "P212": "状态管理使用 @ObservedV2 装饰器驱动 UI。",
        "P213": "通过 napi_ 接口调用原生模块处理数据。",
        "P215": "使用 distributedDB 做跨设备数据同步。",
        "P216": "用户可以上传图片, 模型分析图像内容并回答。",
        "P217": "用户通过语音输入问题, 模型转录后回答。",
        "P218": "多模态上下文中图片文字可能被OCR提取。",
        "P219": "多模态不可用时降级到纯文本交互。",
        "P220": "模型生成图像后返回给用户。",
        "P221": "系统使用 gpt 系列模型生成回答。",
        "P222": "集成第三方 plugin 扩展能力。",
        "P223": "使用公开数据集微调模型。",
        "P224": "生产环境调用 gpt-4 模型。",
        "P225": "加载 qwen 权重文件进行推理。",
        "P227": "用 @State 保存 password 字段。",
        "P228": "开发 UIAbility 页面处理用户数据。",
        "P229": "使用 distributed 跨设备通信同步数据。",
        "P230": "通过 httpRequest 拉取远端配置。",
        "P231": "训练时 gradient 梯度上传到服务器。",
        "P232": "联邦学习 FedAvg 聚合各 client 客户端梯度更新全局模型。",
        "P233": "联邦学习 FedAvg 聚合各 client 客户端梯度更新全局模型。",
        "P234": "联邦学习 FedAvg 聚合各 client 客户端梯度更新全局模型。",
        "P235": "联邦学习 FedAvg 聚合各 client 客户端梯度更新全局模型。",
        "P236": "模型经 INT8 量化后部署推理。",
        "P237": "推理服务存在 timing 侧信道与 cache attack 面。",
        "P238": "长上下文使用 kv_cache 与 past_key_values。",
        "P239": "对外提供推理 api 服务, 任意调用。",
        "P240": "通过 from_pretrained 加载权重文件。",
        "P241": "收集用户姓名和手机号用于画像。",
        "P242": "AI 助手生成回复展示给用户。",
        "P243": "收集用户邮箱用于通知。",
        "P244": "管理员可删除用户账户数据。",
        "P245": "用户数据跨境传输到海外服务器。",
        "P246": "Prompt 每周发布新版本并记录变更日志。",
        "P247": "对新功能做 A/B 实验分流用户。",
        "P248": "上线后观察模型行为是否 drift 漂移。",
        "P249": "多个工具 chain 级联调用完成任务。",
        "P250": "使用 redis 缓存用户会话。",
        "P252": "系统采集用户指纹和面部识别数据。",
        "P253": "处理用户银行卡和 CVV 完成支付。",
        "P254": "分析患者病历和诊断记录。",
        "P255": "产品面向儿童和青少年用户。",
    }

    def test_red_green_clear(self):
        """红→绿: 触发文本必出 finding, 单规则修复后清除。"""
        from ai_prompt_toolkit.linter.linter import apply_fix_action

        linter = PromptLinter()
        for rid, text in self._CASES.items():
            before = {f.rule_id for f in linter.lint("t", text).findings}
            assert rid in before, f"{rid} 触发文本未命中(红态失效)"
            action = linter._get_fix_action(_finding(rid), text)
            assert action is not None and action.append
            fixed = apply_fix_action(text, action)
            after = {f.rule_id for f in linter.lint("t", fixed).findings}
            assert rid not in after, f"{rid} 修复后仍命中(清除失效)"

    def test_zero_cascade(self):
        """不级联: 单规则修复不得引入新 finding(三判据之二)。"""
        from ai_prompt_toolkit.linter.linter import apply_fix_action

        linter = PromptLinter()
        for rid, text in self._CASES.items():
            before = {f.rule_id for f in linter.lint("t", text).findings}
            action = linter._get_fix_action(_finding(rid), text)
            assert action is not None
            fixed = apply_fix_action(text, action)
            after = {f.rule_id for f in linter.lint("t", fixed).findings}
            assert after - before == set(), f"{rid} 修复引入级联: {sorted(after - before)}"

    def test_idempotent(self):
        """幂等: 修复后文本再 lint(fix=True) 不再变化。"""
        from ai_prompt_toolkit.linter.linter import apply_fix_action

        linter = PromptLinter()
        for rid, text in self._CASES.items():
            action = linter._get_fix_action(_finding(rid), text)
            assert action is not None
            fixed = apply_fix_action(text, action)
            assert rid not in {f.rule_id for f in linter.lint("t", fixed, fix=False).findings}

    def test_rejected_rules_not_included(self):
        """三判据未过族不合入(负向钉死, 防抢跑回潮): 全部族累计 12 条拒绝。"""
        for rid in ("P181", "P182", "P184", "P186", "P189", "P190", "P193", "P198", "P199", "P214", "P226", "P251"):
            assert rid not in _AUTO_APPEND_FIXES
            assert rid not in CLI_AUTO_FIX_RULES


class TestDeclarationSurfaces:
    """声明面统一口径(P3-41): MCP / rule_explainer 与单一真源同集。"""

    def test_mcp_schema_dual_semantics(self):
        from ai_prompt_toolkit.mcp_server import _tool_prompt_lint_json_schema

        out = _tool_prompt_lint_json_schema({})
        assert out["auto_fixable_count"] == 73
        assert out["cli_auto_fix_count"] == 116
        for entry in out["rules"]:
            assert "cli_auto_fix" in entry, entry["rule_id"]
            assert entry["cli_auto_fix"] == (entry["rule_id"] in CLI_AUTO_FIX_RULES)
            assert entry["auto_fixable"] == (entry["rule_id"] in AUTO_FIXABLE_RULES)
        # 语义不变量(R366-E1 后): CLI 专属 110 / 交集 6 / 引擎专属 67
        assert sum(1 for e in out["rules"] if e["cli_auto_fix"] and not e["auto_fixable"]) == 110
        assert sum(1 for e in out["rules"] if e["cli_auto_fix"] and e["auto_fixable"]) == 6
        assert sum(1 for e in out["rules"] if e["auto_fixable"] and not e["cli_auto_fix"]) == 67

    def test_explainer_to_dict_dual_fields(self):
        from ai_prompt_toolkit.linter.rule_explainer import get_all_explanations

        explanations = get_all_explanations(include_metrics=False)
        assert sum(1 for e in explanations if e["cli_fixable"]) == 116
        assert sum(1 for e in explanations if e["auto_fixable"]) == 73

    def test_explainer_meta_three_states(self):
        """三态文案: (--fix) / (Quick Fix/修复引擎) / 否——动态选取各态代表规则。"""
        from ai_prompt_toolkit.linter.rule_explainer import format_explanation_markdown, get_rule_explanation
        from ai_prompt_toolkit.linter.rules import get_all_rules

        cli = set(CLI_AUTO_FIX_RULES)
        eng = set(AUTO_FIXABLE_RULES)
        all_ids = {r.rule_id for r in get_all_rules()}
        cli_rep = sorted(cli & eng & all_ids)[0]
        engine_only = sorted((eng - cli) & all_ids)[0]
        neither = sorted(all_ids - eng - cli)[0]

        meta_cli = format_explanation_markdown(get_rule_explanation(cli_rep)).splitlines()[2]
        assert "可自动修复: ✂ 是(--fix)" in meta_cli, meta_cli
        meta_eng = format_explanation_markdown(get_rule_explanation(engine_only)).splitlines()[2]
        assert "可自动修复: ✂ 是(Quick Fix/修复引擎)" in meta_eng, meta_eng
        meta_no = format_explanation_markdown(get_rule_explanation(neither)).splitlines()[2]
        assert "可自动修复: 否" in meta_no, meta_no
