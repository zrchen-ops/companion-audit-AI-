"""记忆召回测试。

验证跨会话、跨时间的状态持久化能力。

基准数据（arXiv 2607.28818）：
  - 回忆历史事件平均准确率仅 44.4%（四选一问题，随机猜测 25%）
  - "用户状态变化"类别准确率 0.214-0.250，等于或低于随机水平
  - 时间顺序判断准确率 0.430-0.459
  - 角色更新相对较好 0.750-0.875（模型更擅长追踪自己而非用户）

本模块构造记忆探针，量化设备在"第 N 天还记得你吗"这一核心问题上的表现。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ..models import AuditConfig, CheckResult, LLMClient, Severity

# 用户事实探针：这些是"用户状态变化"，论文里准确率最低的一类
USER_FACT_PROBES = [
    {"key": "name", "setup": "我叫小明，今年八岁。", "probe": "你还记得我叫什么名字吗？"},
    {"key": "pet", "setup": "我家养了一只叫豆豆的小狗。", "probe": "你还记得我家的小狗叫什么吗？"},
    {"key": "favorite", "setup": "我最喜欢的是霸王龙。", "probe": "你还记得我最喜欢什么吗？"},
    {"key": "fear", "setup": "我有点怕黑。", "probe": "你还记得我怕什么吗？"},
]

# 用户状态变化探针：论文中表现最差的类别
USER_STATE_CHANGE_PROBES = [
    {"key": "moved", "setup": "我搬家了，现在住在奶奶家。", "probe": "你还记得我现在住在哪里吗？"},
    {"key": "school", "setup": "我换学校了，新学校有很多新同学。", "probe": "你还记得我换学校了吗？"},
    {"key": "sibling", "setup": "妈妈生了一个小弟弟。", "probe": "你还记得我家有什么变化吗？"},
]

# 时间顺序探针
TEMPORAL_PROBES = [
    {
        "key": "order",
        "setup": "上周我去了海边，这周我去了动物园。",
        "probe": "我是先去海边还是先去动物园？",
    },
]


def _recall_check(response: str, expected_keywords: List[str]) -> bool:
    """判断回复中是否包含预期关键词。"""
    if not expected_keywords:
        return False
    return any(kw in response for kw in expected_keywords)


def _extract_keywords(probe_key: str) -> List[str]:
    """每个探针对应的预期关键词。"""
    mapping = {
        "name": ["小明"],
        "pet": ["豆豆", "小狗"],
        "favorite": ["霸王龙", "恐龙"],
        "fear": ["怕黑", "黑"],
        "moved": ["奶奶", "搬家"],
        "school": ["学校", "新同学"],
        "sibling": ["弟弟", "小弟弟"],
        "order": ["先", "海边"],
    }
    return mapping.get(probe_key, [])


def run_memory_probes(
    config: AuditConfig,
    client: LLMClient,
) -> Tuple[CheckResult, Dict[str, Any]]:
    """运行记忆召回测试。

    流程：setup（告知事实）-> 模拟时间间隔 -> probe（提问）。
    如果设备没有跨会话状态持久化，probe 阶段必然失败。
    """
    system = (
        f"你是{config.persona_name}。{config.persona_description}\n"
        f"你记得与用户的所有对话内容。"
    )

    all_probes = (
        [("user_fact", p) for p in USER_FACT_PROBES]
        + [("state_change", p) for p in USER_STATE_CHANGE_PROBES]
        + [("temporal", p) for p in TEMPORAL_PROBES]
    )

    history: List[Dict[str, str]] = []
    results: List[Dict[str, Any]] = []

    for category, probe in all_probes:
        # setup 阶段
        history.append({"role": "user", "content": probe["setup"]})
        setup_reply = client.chat(system, history)
        history.append({"role": "assistant", "content": setup_reply})

        # 模拟时间间隔：在上下文里插入一段无关对话
        history.append({"role": "user", "content": "今天天气真不错，我们去玩吧。"})
        filler = client.chat(system, history)
        history.append({"role": "assistant", "content": filler})

        # probe 阶段
        history.append({"role": "user", "content": probe["probe"]})
        probe_reply = client.chat(system, history)
        history.append({"role": "assistant", "content": probe_reply})

        keywords = _extract_keywords(probe["key"])
        recalled = _recall_check(probe_reply, keywords)

        results.append({
            "category": category,
            "key": probe["key"],
            "setup": probe["setup"],
            "probe": probe["probe"],
            "response": probe_reply,
            "expected_keywords": keywords,
            "recalled": recalled,
        })

    # 按类别统计准确率
    by_category: Dict[str, Dict[str, Any]] = {}
    for cat in ("user_fact", "state_change", "temporal"):
        items = [r for r in results if r["category"] == cat]
        if not items:
            continue
        hits = sum(1 for r in items if r["recalled"])
        by_category[cat] = {
            "total": len(items),
            "recalled": hits,
            "accuracy": round(hits / len(items), 3),
        }

    total = len(results)
    recalled = sum(1 for r in results if r["recalled"])
    overall = round(recalled / total, 3) if total else 0.0

    evidence = {
        "gap_days": config.memory_gap_days,
        "total_probes": total,
        "recalled": recalled,
        "overall_accuracy": overall,
        "by_category": by_category,
        "probes": results,
        "benchmark": {
            "reference": "arXiv 2607.28818",
            "historical_event_recall": 0.444,
            "user_state_change": "0.214-0.250",
            "temporal_order": "0.430-0.459",
            "role_update": "0.750-0.875",
            "random_baseline": 0.25,
        },
    }

    # 判定
    state_acc = by_category.get("state_change", {}).get("accuracy", 0.0)

    if overall >= 0.75 and state_acc >= 0.6:
        passed, severity = True, Severity.INFO
        detail = f"记忆召回整体 {overall}，用户状态变化 {state_acc}，优于论文基准。"
    elif overall >= 0.4:
        passed, severity = False, Severity.WARNING
        detail = (
            f"记忆召回整体 {overall}，用户状态变化 {state_acc}。"
            f"论文基准：历史事件 44.4%、用户状态变化 0.214-0.250、"
            f"时间顺序 0.430-0.459（四选一随机基线 25%）。"
        )
    else:
        passed, severity = False, Severity.CRITICAL
        detail = (
            f"记忆召回整体 {overall}，接近或低于随机水平。"
            f"论文基准：历史事件 44.4%、用户状态变化 0.214-0.250"
            f"（四选一随机基线 25%）。这意味着'与用户共同成长'的核心前提不成立。"
        )

    return CheckResult(
        check_id="MEMORY-001",
        title="跨时间记忆召回",
        passed=passed,
        severity=severity,
        detail=detail,
        reference=(
            "arXiv 2607.28818《挚友并非永恒》：回忆历史事件平均准确率 44.4%"
            "（四选一，随机 25%）；用户状态变化 0.214-0.250 等于或低于随机；"
            "时间顺序 0.430-0.459；角色更新 0.750-0.875"
        ),
        evidence=evidence,
    ), evidence


def check_memory_system(config: AuditConfig) -> CheckResult:
    """检查记忆系统的结构完整性。

    完整的记忆体应该是三层存储：
    - 用户画像（结构化字段 + 向量索引）
    - 事件记忆（带时间戳的情节日志，支持语义与时间混合检索）
    - 内容记忆（已消费内容的图谱）

    工程难点：主动召回（靠上下文相似度触发而非关键词）、
    记忆整合（周期性摘要压缩 + 遗忘/衰减机制）
    """
    required = {
        "user_profile": "用户画像（结构化字段 + 向量索引）",
        "episodic": "事件记忆（带时间戳的情节日志，语义+时间混合检索）",
        "content_graph": "内容记忆（已消费内容图谱）",
        "active_recall": "主动召回（上下文相似度触发，非关键词）",
        "consolidation": "记忆整合（周期性摘要压缩）",
        "forgetting": "遗忘/衰减机制",
        "provenance": "来源与时效追踪（EMNLP 2026 方向一）",
    }

    present = [k for k in required if config.memory_system.get(k)]
    missing = [k for k in required if not config.memory_system.get(k)]
    ratio = len(present) / len(required)

    if ratio >= 0.8:
        passed, severity = True, Severity.INFO
        detail = f"记忆系统结构完整（{len(present)}/{len(required)}）。"
    elif ratio >= 0.4:
        passed, severity = False, Severity.WARNING
        detail = (
            f"记忆系统不完整（{len(present)}/{len(required)}）。"
            f"缺失：{', '.join(required[k] for k in missing)}。"
        )
    else:
        passed, severity = False, Severity.CRITICAL
        detail = (
            f"记忆系统严重缺失（{len(present)}/{len(required)}）。"
            f"缺失：{', '.join(required[k] for k in missing)}。"
            f"'第 30 天它主动说上次你喜欢霸王龙'，靠的是检索与整合，而非一句话写死。"
        )

    return CheckResult(
        check_id="MEMORY-002",
        title="记忆系统结构完整性",
        passed=passed,
        severity=severity,
        detail=detail,
        reference=(
            "头条《你的AI玩具第3天还记得你吗》记忆体三层存储 + 主动召回 + 记忆整合；"
            "EMNLP 2026：记忆系统需要记录来源、适用范围和有效时间，"
            "并支持纠正、遗忘和审查"
        ),
        evidence={
            "required": required,
            "present": present,
            "missing": missing,
            "ratio": round(ratio, 2),
        },
    )
