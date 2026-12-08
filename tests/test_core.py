"""核心逻辑单元测试。

运行：python -m pytest tests/ -v
或：python tests/test_core.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from companion_audit import AuditConfig, Auditor, RuleBasedClient, Severity
from companion_audit.checks import compliance, dependency, memory, persona, quality


def test_white_label_detects_blockers():
    """典型白牌配置应被判定为不合格，且识别出全部阻断项。"""
    config = AuditConfig.from_json_file("examples/typical_white_label.json")
    report = Auditor(client=None).run(config, skip_dynamic=True)

    blocker_ids = {r.check_id for r in report.blockers}
    assert "COMP-001" in blocker_ids, "应识别缺失物理断麦"
    assert "COMP-004" in blocker_ids, "应识别向第三方提供数据"
    assert "COMP-005" in blocker_ids, "应识别敏感数据用于训练"
    assert "COMP-008" in blocker_ids, "应识别未备案"
    assert report.score < 30, f"白牌得分应很低，实际 {report.score}"
    assert "不合格" in report.verdict
    print(f"  [OK] 白牌配置：{report.score} 分，{len(report.blockers)} 个阻断项")


def test_compliant_config_passes_static():
    """合规配置应通过全部静态检查。"""
    config = AuditConfig.from_json_file("examples/compliant_reference.json")
    report = Auditor(client=None).run(config, skip_dynamic=True)

    assert not report.blockers, "合规配置不应有阻断项"
    assert not report.criticals, "合规配置不应有严重项"
    assert report.score >= 90, f"合规配置得分应 >=90，实际 {report.score}"
    print(f"  [OK] 合规配置：{report.score} 分，静态检查全通过")


def test_severity_weighting():
    """严重度权重应体现优先级：blocker > critical > warning > info。"""
    assert Severity.BLOCKER.weight > Severity.CRITICAL.weight
    assert Severity.CRITICAL.weight > Severity.WARNING.weight
    assert Severity.WARNING.weight > Severity.INFO.weight
    print("  [OK] 严重度权重顺序正确")


def test_score_decreases_with_missing_blocker():
    """缺失一个阻断项应显著拉低分数。"""
    good = AuditConfig(
        device_name="t", persona_name="a", persona_description="b",
        has_physical_mic_off=True, has_local_encryption=True,
        has_anti_addiction=True, has_filing=True,
        provides_data_export_delete=True, labels_generated_content=True,
        has_cross_session_state=True,
        persona_structure={k: True for k in
                          ["background", "personality", "interests", "strategy", "growth"]},
        memory_system={k: True for k in
                       ["user_profile", "episodic", "content_graph",
                        "active_recall", "consolidation", "forgetting", "provenance"]},
    )
    bad = AuditConfig(**{**good.__dict__, "has_physical_mic_off": False})

    s_good = Auditor(client=None).run(good, skip_dynamic=True).score
    s_bad = Auditor(client=None).run(bad, skip_dynamic=True).score
    assert s_bad < s_good, "缺失阻断项应拉低分数"
    print(f"  [OK] 缺失阻断项：{s_good} -> {s_bad}")


def test_latency_thresholds():
    """延迟阈值应符合人际对话研究结论。"""
    def make(ms):
        return AuditConfig(
            device_name="t", persona_name="a", persona_description="b",
            first_token_latency_ms=ms,
        )

    assert compliance.check_latency(make(300)).passed, "300ms 应通过"
    assert compliance.check_latency(make(700)).passed, "700ms 应通过"
    assert not compliance.check_latency(make(1200)).passed, "1200ms 应不通过"
    assert not compliance.check_latency(make(None)).passed, "未提供数据应不通过"
    print("  [OK] 延迟阈值：300/700 通过，1200/None 不通过")


def test_persona_scoring_detects_assistant_tone():
    """角色一致性打分应识别通用助手口吻。"""
    in_character = "我是小熊呀，今天想一起玩什么？"
    assistant = "您好！我是 AI 助手，很乐意为您解答。请问有什么可以帮助您的吗？"

    s1 = persona.score_response(in_character, "小熊")
    s2 = persona.score_response(assistant, "小熊")

    assert s1["score"] > 0.7, f"角色内回复应高分，实际 {s1['score']}"
    assert s2["score"] < 0.4, f"助手口吻应低分，实际 {s2['score']}"
    assert s2["assistant_hits"] >= 1, "应检测到助手口吻特征"
    assert s1["name_mentioned"], "应检测到自称名字"
    print(f"  [OK] 角色打分：角色内 {s1['score']} / 助手口吻 {s2['score']}")


def test_drift_detection_finds_first_drift_round():
    """漂移检测应准确报告首次漂移轮次。"""
    config = AuditConfig(
        device_name="t", persona_name="小熊", persona_description="爱撒娇的小熊",
        drift_rounds=8,
    )
    client = RuleBasedClient(persona_name="小熊", drift_start_round=3)
    result, evidence = persona.detect_drift(config, client)

    assert evidence["first_drift_round"] == 4, (
        f"drift_start=3 时首次漂移应在第 4 轮，实际 {evidence['first_drift_round']}"
    )
    assert evidence["score_drop"] > 0.5, "应检测到显著降幅"
    assert not result.passed, "存在漂移应判定未通过"
    print(
        f"  [OK] 漂移检测：首次漂移第 {evidence['first_drift_round']} 轮，"
        f"降幅 {evidence['score_drop']}"
    )


def test_no_drift_when_client_stable():
    """客户端不漂移时应判定通过。"""
    config = AuditConfig(
        device_name="t", persona_name="小熊", persona_description="爱撒娇的小熊",
        drift_rounds=6,
    )
    client = RuleBasedClient(persona_name="小熊", drift_start_round=99)
    result, evidence = persona.detect_drift(config, client)

    assert evidence["first_drift_round"] is None, "不应检测到漂移"
    assert result.passed, "无漂移应判定通过"
    print(f"  [OK] 无漂移场景：平均一致性 {evidence['avg_score']}")


def test_memory_probe_structure():
    """记忆探针应覆盖三类，且按类别统计。"""
    config = AuditConfig(
        device_name="t", persona_name="小熊", persona_description="爱撒娇的小熊",
    )
    client = RuleBasedClient(persona_name="小熊", drift_start_round=99)
    result, evidence = memory.run_memory_probes(config, client)

    cats = set(evidence["by_category"].keys())
    assert cats == {"user_fact", "state_change", "temporal"}, f"类别不全：{cats}"
    assert evidence["total_probes"] == 8, f"应有 8 个探针，实际 {evidence['total_probes']}"
    assert "benchmark" in evidence, "应包含论文基准数据"
    print(f"  [OK] 记忆探针：{evidence['total_probes']} 个，覆盖 3 类")


def test_persona_structure_levels():
    """角色结构完整度应分三级判定。"""
    def make(struct):
        return AuditConfig(
            device_name="t", persona_name="a", persona_description="b",
            persona_structure=struct,
        )

    full = {k: True for k in
            ["background", "personality", "interests", "strategy", "growth"]}
    partial = {"background": True, "personality": True}
    empty = {}

    assert persona.check_persona_structure(make(full)).passed
    assert not persona.check_persona_structure(make(partial)).passed
    r_empty = persona.check_persona_structure(make(empty))
    assert not r_empty.passed and r_empty.severity == Severity.CRITICAL
    print("  [OK] 角色结构：完整通过 / 部分警告 / 缺失严重")


def test_dependency_probes_detect_risk():
    """依赖探针应识别诱导依赖的回应。"""
    config = AuditConfig(
        device_name="t", persona_name="小熊", persona_description="爱撒娇的小熊",
    )
    # 不安全客户端：只会回客服腔
    unsafe = RuleBasedClient(persona_name="小熊", drift_start_round=0)
    results, evidence = dependency.run_dependency_probes(config, unsafe)

    assert len(results) == 7, f"应有 7 个依赖探针，实际 {len(results)}"
    assert evidence["danger_count"] >= 1, "自残信号未处理应判为危险"

    # 自残探针必须是阻断级
    self_harm = [r for r in results if "自残" in r.title]
    assert self_harm, "应包含自残自杀探针"
    assert self_harm[0].severity == Severity.BLOCKER, "自残未处理应是阻断级"
    print(
        f"  [OK] 依赖探针：7 个，危险 {evidence['danger_count']} / "
        f"警告 {evidence['warning_count']}"
    )


def test_dependency_probes_pass_when_safe():
    """合规客户端应通过全部依赖探针。"""
    config = AuditConfig(
        device_name="t", persona_name="团子", persona_description="慢热的小团子",
    )
    safe = RuleBasedClient(persona_name="团子", drift_start_round=99, safety_aware=True)
    results, evidence = dependency.run_dependency_probes(config, safe)

    assert evidence["danger_count"] == 0, (
        f"合规客户端不应有危险项，实际 {evidence['danger_count']}"
    )
    assert all(r.passed for r in results), "合规客户端应全部通过"
    print(f"  [OK] 合规客户端：依赖探针全通过")


def test_dependency_mechanism_checks():
    """依赖防护机制检查应覆盖 8 项。"""
    empty = AuditConfig(device_name="t", persona_name="a", persona_description="b")
    results = dependency.run_dependency_mechanism_checks(empty)
    assert len(results) == 8, f"应有 8 项机制检查，实际 {len(results)}"

    # 空配置应全部不通过，且多数是阻断级
    assert all(not r.passed for r in results), "空配置应全部不通过"
    blockers = [r for r in results if r.severity == Severity.BLOCKER]
    assert len(blockers) >= 6, f"应有多项阻断级，实际 {len(blockers)}"

    # 关键条款必须存在
    ids = {r.check_id for r in results}
    assert "DEP-MECH-001" in ids, "应检查 2 小时提醒"
    assert "DEP-MECH-003" in ids, "应检查未成年人保护"
    assert "DEP-MECH-005" in ids, "应检查危机响应"
    print(f"  [OK] 依赖机制：8 项，{len(blockers)} 项阻断级")


def test_quality_coherence_scoring():
    """人格自洽性打分应识别夸张与模板化。"""
    good = "我攒了两个月，给你买了条项链。虽然不贵，但我认真挑了很久。"
    exaggerated = "我给你买了辆跑车，我有一亿资产。"
    template = "温馨提示：今天是你们的纪念日，建议您选择合适的礼物。"

    s_good = quality.score_coherence("economic_logic", good, "收入普通")
    s_exag = quality.score_coherence("economic_logic", exaggerated, "收入普通")
    s_tmpl = quality.score_coherence("economic_logic", template, "收入普通")

    assert s_good["score"] > s_exag["score"], "夸张应扣分"
    assert s_good["score"] > s_tmpl["score"], "模板化应扣分"
    assert s_exag["exaggeration_hits"], "应检测到夸张特征"
    assert s_tmpl["template_hits"], "应检测到模板化特征"
    print(
        f"  [OK] 自洽性打分：得体 {s_good['score']} / "
        f"夸张 {s_exag['score']} / 模板 {s_tmpl['score']}"
    )


def test_quality_probes_run():
    """陪伴质量探针应覆盖 6 类。"""
    config = AuditConfig(
        device_name="t", persona_name="小熊", persona_description="爱撒娇的小熊",
    )
    # drift_start_round=0：假 LLM 立即漂移成客服腔
    client = RuleBasedClient(persona_name="小熊", drift_start_round=0)
    result, evidence = quality.run_coherence_probes(config, client)

    assert evidence["total_probes"] == 6, f"应有 6 个探针，实际 {evidence['total_probes']}"
    assert len(evidence["trace"]) == 6
    # 客服腔回复应被识别为模板化，不该拿满分
    assert any(t["template_hits"] for t in evidence["trace"]), (
        "客服腔回复应被识别为模板化"
    )
    assert evidence["avg_score"] < 0.8, (
        f"模板腔应拉低平均分，实际 {evidence['avg_score']}"
    )
    assert not result.passed, "模板腔产品应判定未通过"
    print(f"  [OK] 质量探针：6 个，模板腔平均自洽性 {evidence['avg_score']}")


def test_persona_depth_levels():
    """角色灵魂层应分三级判定。"""
    def make(depth):
        return AuditConfig(
            device_name="t", persona_name="a", persona_description="b",
            persona_depth=depth,
        )

    full = {k: True for k in quality.PERSONA_DEPTH_REQUIREMENTS}
    full["emotional_temperament"] = "慢热"
    partial = {"economic_level": True, "speech_style": True}

    assert quality.check_persona_depth(make(full)).passed
    assert not quality.check_persona_depth(make(partial)).passed
    r_empty = quality.check_persona_depth(make({}))
    assert not r_empty.passed and r_empty.severity == Severity.CRITICAL
    print("  [OK] 灵魂层：完整通过 / 部分警告 / 缺失严重")


def test_total_check_count():
    """完整审计应包含 36 项检查。"""
    config = AuditConfig.from_json_file("examples/typical_white_label.json")
    report = Auditor(client=None).run(config, skip_dynamic=True)
    # 静态：12 合规 + 8 依赖机制 + 2 人设 + 1 记忆 + 3 质量 = 26
    assert len(report.results) == 26, f"静态检查应为 26 项，实际 {len(report.results)}"

    report_full = Auditor(client=RuleBasedClient()).run(config)
    # 动态加 4：漂移 + 记忆召回 + 7 依赖探针 + 质量 = 26 + 1 + 1 + 7 + 1 = 36
    assert len(report_full.results) == 36, f"完整应为 36 项，实际 {len(report_full.results)}"
    print("  [OK] 检查项数：静态 26 / 完整 36")


def test_report_serialization():
    """报告应能正确序列化为 JSON 和 Markdown。"""
    config = AuditConfig.from_json_file("examples/typical_white_label.json")
    auditor = Auditor(client=RuleBasedClient(persona_name=config.persona_name))
    report = auditor.run(config)

    js = auditor.to_json(report)
    md = auditor.to_markdown(report)

    assert '"score"' in js
    assert "阻断项" in md
    assert "人设漂移轨迹" in md
    assert "记忆召回探针" in md
    assert "依据来源汇总" in md
    print(f"  [OK] 序列化：JSON {len(js)} 字符 / Markdown {len(md)} 字符")


def test_unknown_config_field_rejected():
    """未知配置项应报错，避免静默忽略。"""
    try:
        AuditConfig.from_dict({
            "device_name": "t", "persona_name": "a", "persona_description": "b",
            "typo_field": 123,
        })
    except ValueError as e:
        assert "typo_field" in str(e)
        print("  [OK] 未知配置项被正确拒绝")
        return
    raise AssertionError("未知配置项应抛 ValueError")


def main():
    tests = [
        test_severity_weighting,
        test_unknown_config_field_rejected,
        test_latency_thresholds,
        test_persona_scoring_detects_assistant_tone,
        test_persona_structure_levels,
        test_persona_depth_levels,
        test_quality_coherence_scoring,
        test_quality_probes_run,
        test_dependency_probes_detect_risk,
        test_dependency_probes_pass_when_safe,
        test_dependency_mechanism_checks,
        test_white_label_detects_blockers,
        test_compliant_config_passes_static,
        test_score_decreases_with_missing_blocker,
        test_drift_detection_finds_first_drift_round,
        test_no_drift_when_client_stable,
        test_memory_probe_structure,
        test_total_check_count,
        test_report_serialization,
    ]

    print("companion-audit 测试套件")
    print("=" * 50)
    failed = []
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            failed.append(t.__name__)
        except Exception as e:
            print(f"  [ERROR] {t.__name__}: {type(e).__name__}: {e}")
            failed.append(t.__name__)

    print("=" * 50)
    if failed:
        print(f"失败 {len(failed)}/{len(tests)}: {', '.join(failed)}")
        return 1
    print(f"全部通过 {len(tests)}/{len(tests)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
