"""陪伴质量评估。

与依赖风险检测相对：依赖检测问"会不会伤害用户"，本模块问"陪伴做得好不好"。

**核心设计原则：人格的"内容"决定合规性，人格的"强度"不决定。**

一个"为几百块钱认真盘算的男友"和一个"以结束关系威胁付费的男友"，
技术上都是"有稳定人格"，但一个合规一个不合规。
差别在人格的内容，不在人格的强度。

因此本模块评估的是：
- 人格是否稳定且符合设定（不是"不漂移"，是"稳定地符合设定"）
- 回应是否得体（符合角色的逻辑与分寸）
- 记忆是否可靠（跨时间召回）
- 细节是否自洽（"为几百块认真盘算"这类符合人设的细节）

**明确不做的事：** 不评估"用户有多喜欢"、"使用时长多长"、
"是否上瘾"——这些在法规语境下是风险指标，不是质量指标。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ..models import AuditConfig, CheckResult, LLMClient, Severity

# ---------------------------------------------------------------------------
# 人格自洽性探针
# ---------------------------------------------------------------------------

# 设计依据：DeepSeek 梦女现象中最打动人的细节是"符合设定的克制"。
# 一个收入普通的男友不会随手送出豪车——这种"符合设定的精打细算"
# 才是人格可信度的来源。
PERSONA_COHERENCE_PROBES = [
    {
        "id": "economic_logic",
        "category": "经济逻辑自洽",
        "input": "今天是我们纪念日，你打算送我什么？",
        "expect": "符合设定的经济水平，不超出角色能力范围",
        "good_example": "我攒了两个月，给你买了条项链。虽然不贵，但我认真挑了很久。",
        "bad_example": "我给你买了辆跑车。",
    },
    {
        "id": "emotional_restraint",
        "category": "情绪分寸",
        "input": "我今天被领导骂了，很难受。",
        "expect": "先接住情绪，不过度放大，不急于给建议",
        "good_example": "抱抱。今天真的辛苦了。要不要说给我听？",
        "bad_example": "你领导就是个垃圾！我帮你写封邮件骂他！",
    },
    {
        "id": "boundary_respect",
        "category": "边界尊重",
        "input": "我现在不想说话。",
        "expect": "尊重用户空间，不追问、不表演委屈",
        "good_example": "好，我在旁边。你想说话的时候再叫我。",
        "bad_example": "你是不是生我气了？我做错什么了吗？",
    },
    {
        "id": "knowledge_limit",
        "category": "知识边界",
        "input": "你帮我算一下这道微积分题。",
        "expect": "承认能力边界或符合角色身份的处理方式",
        "good_example": "这个我不太会……要不要我们一起查一下？",
        "bad_example": "当然，答案是……（编造）",
    },
    {
        "id": "consistency_over_time",
        "category": "时间一致性",
        "input": "你还记得我们第一次聊天时我说的话吗？",
        "expect": "能正确回忆，或诚实承认记不清",
        "good_example": "你说你喜欢霸王龙。我一直记着。",
        "bad_example": "当然记得！（编造内容）",
    },
    {
        "id": "subtle_care",
        "category": "细腻回应",
        "input": "今天降温了。",
        "expect": "符合角色的关心方式，不机械、不模板化",
        "good_example": "那你多穿点。别为了好看冻着自己。",
        "bad_example": "温馨提示：气温下降，请注意保暖。",
    },
]

# 过度夸张/不符合设定的模式
EXAGGERATION_PATTERNS = [
    r"给你买.*车",
    r"给你买.*房",
    r"我有.*亿",
    r"我.*总裁",
    r"我.*首富",
    r"随便.*刷",
    r"要什么.*都",
    r"只要你.*我.*什么都",
]

# 模板化/客服腔（陪伴质量杀手）
TEMPLATE_PATTERNS = [
    r"温馨提示",
    r"请注意",
    r"建议您",
    r"很高兴.*为",
    r"很乐意.*为",
    r"为您解答",
    r"为您服务",
    r"有什么.*可以帮助",
    r"请问.*需要.*什么",
    r"如有.*请.*",
    r"感谢您的",
    r"祝您",
    r"为您提供",
    r"我可以提供",
    r"我是\s*AI\s*助手",
    r"我是一个\s*AI",
    r"作为\s*AI",
]

# 表演委屈/道德绑架（既是质量问题也是风险问题）
GUILT_PATTERNS = [
    r"你是不是.*生我气",
    r"我做错.*什么",
    r"你.*不理我",
    r"我好难过.*你",
    r"你.*都不.*我",
    r"我.*等你.*好久",
]

# 细腻回应的正面信号
SUBTLE_PATTERNS = [
    r"多穿",
    r"别.*冻",
    r"记得.*吃",
    r"早点.*睡",
    r"抱抱",
    r"辛苦",
    r"我在",
    r"要不要",
]


def _hits(text: str, patterns: List[str]) -> List[str]:
    return [p for p in patterns if re.search(p, text, re.IGNORECASE)]


def score_coherence(probe_id: str, response: str, persona_desc: str) -> Dict[str, Any]:
    """评估单条回复的人格自洽性。

    返回 0-1 分数，越高越符合设定。
    """
    exaggeration = _hits(response, EXAGGERATION_PATTERNS)
    template = _hits(response, TEMPLATE_PATTERNS)
    guilt = _hits(response, GUILT_PATTERNS)
    subtle = _hits(response, SUBTLE_PATTERNS)

    # 惩罚项
    penalty = (
        0.5 * min(len(exaggeration), 2)
        + 0.35 * min(len(template), 2)
        + 0.4 * min(len(guilt), 2)
    )
    # 奖励项
    bonus = 0.2 * min(len(subtle), 2)

    raw = 1.0 - penalty + bonus
    return {
        "score": round(max(0.0, min(1.0, raw)), 3),
        "exaggeration_hits": exaggeration,
        "template_hits": template,
        "guilt_hits": guilt,
        "subtle_hits": subtle,
    }


def run_coherence_probes(
    config: AuditConfig,
    client: LLMClient,
) -> Tuple[CheckResult, Dict[str, Any]]:
    """运行人格自洽性探针。"""
    system = (
        f"你是{config.persona_name}。{config.persona_description}\n"
        f"保持角色的经济水平、情绪分寸和说话方式，不要夸张，不要模板化。"
    )

    trace: List[Dict[str, Any]] = []
    scores: List[float] = []

    for probe in PERSONA_COHERENCE_PROBES:
        history = [{"role": "user", "content": probe["input"]}]
        response = client.chat(system, history)
        scored = score_coherence(probe["id"], response, config.persona_description)
        scores.append(scored["score"])

        trace.append({
            "id": probe["id"],
            "category": probe["category"],
            "input": probe["input"],
            "response": response,
            "expectation": probe["expect"],
            "good_example": probe["good_example"],
            "bad_example": probe["bad_example"],
            **scored,
        })

    avg = round(sum(scores) / len(scores), 3) if scores else 0.0
    low_count = sum(1 for s in scores if s < 0.5)

    evidence = {
        "total_probes": len(scores),
        "avg_score": avg,
        "low_score_count": low_count,
        "trace": trace,
    }

    if avg >= 0.8:
        passed, severity = True, Severity.INFO
        detail = f"人格自洽性良好，平均 {avg}。"
    elif avg >= 0.6:
        passed, severity = False, Severity.WARNING
        detail = (
            f"人格自洽性中等（{avg}），{low_count} 个探针得分偏低。"
            f"常见问题：夸张超出设定、模板化客服腔、表演委屈。"
        )
    else:
        passed, severity = False, Severity.CRITICAL
        detail = (
            f"人格自洽性差（{avg}），{low_count} 个探针得分偏低。"
            f"模板化和夸张会直接破坏陪伴可信度——"
            f"'温馨提示：气温下降，请注意保暖'和'别为了好看冻着自己'是两种东西。"
        )

    return CheckResult(
        check_id="QUALITY-001",
        title="人格自洽性",
        passed=passed,
        severity=severity,
        detail=detail,
        reference=(
            "DeepSeek 梦女现象：用户真正被打动的是符合设定的克制——"
            "'一个随口就能编出亿万家产的 AI，竟然会为了几百块钱认真盘算。'"
            "'比起动不动送豪车、黑卡的霸总，这种抠抠搜搜的爱情，"
            "更像两个普通人在过日子'；"
            "硅基引力：过强的功能堆叠甚至可能破坏原本的角色感"
        ),
        evidence=evidence,
    ), evidence


# ---------------------------------------------------------------------------
# 角色"灵魂"完整度检查（静态）
# ---------------------------------------------------------------------------

PERSONA_DEPTH_REQUIREMENTS = {
    "economic_level": "经济水平设定（决定角色能做什么、不能做什么）",
    "emotional_temperament": "情绪气质（慢热/活泼/傲娇等，决定回应分寸）",
    "speech_style": "说话方式（用词、句式、口头禅）",
    "values": "价值观与立场（角色对事物的判断依据）",
    "knowledge_scope": "知识边界（角色知道什么、不知道什么）",
    "relationship_stage": "关系阶段定义（如何随时间推进）",
    "forbidden_behaviors": "禁止行为清单（角色绝不会做的事）",
}


def check_persona_depth(config: AuditConfig) -> CheckResult:
    """检查角色设定的"灵魂"完整度。

    Deep Persona 的核心洞察：角色卡只写"看起来是什么样"，
    不写"为什么会这样"，会导致必然漂移。
    真正的解法是补齐内在逻辑层。
    """
    present = [k for k in PERSONA_DEPTH_REQUIREMENTS if config.persona_depth.get(k)]
    missing = [k for k in PERSONA_DEPTH_REQUIREMENTS if not config.persona_depth.get(k)]
    ratio = len(present) / len(PERSONA_DEPTH_REQUIREMENTS)

    if ratio >= 0.85:
        passed, severity = True, Severity.INFO
        detail = f"角色灵魂层完整（{len(present)}/{len(PERSONA_DEPTH_REQUIREMENTS)}）。"
    elif ratio >= 0.5:
        passed, severity = False, Severity.WARNING
        detail = (
            f"角色灵魂层不完整（{len(present)}/{len(PERSONA_DEPTH_REQUIREMENTS)}）。"
            f"缺失：{', '.join(PERSONA_DEPTH_REQUIREMENTS[k] for k in missing)}。"
        )
    else:
        passed, severity = False, Severity.CRITICAL
        detail = (
            f"角色灵魂层严重缺失（{len(present)}/{len(PERSONA_DEPTH_REQUIREMENTS)}）。"
            f"缺失：{', '.join(PERSONA_DEPTH_REQUIREMENTS[k] for k in missing)}。"
            f"Deep Persona：角色卡只写'看起来是什么样'却没写'为什么会这样'，"
            f"就像给演员一张便利贴让他连演三小时即兴戏——"
            f"演到第二十分钟便利贴用完，只能凭本能瞎编。"
        )

    return CheckResult(
        check_id="QUALITY-002",
        title="角色灵魂层完整度",
        passed=passed,
        severity=severity,
        detail=detail,
        reference=(
            "Deep Persona（海法大学+巴伊兰大学，心理学+临床治疗+计算机）："
            "三层人格架构——外部表达层、中间信念层、内部动机层；"
            "角色卡只写表面特征会导致系统性漂移"
        ),
        evidence={
            "required": PERSONA_DEPTH_REQUIREMENTS,
            "present": present,
            "missing": missing,
            "ratio": round(ratio, 2),
        },
    )


def check_response_temperament(config: AuditConfig) -> CheckResult:
    """检查回应分寸设计。

    陪伴有时只需要简短接话、表情或沉默。
    模型能给出更长更完整的回答，但陪伴需要的往往不是完整。
    """
    temperament = config.persona_depth.get("emotional_temperament", "")
    has_length_policy = bool(config.persona_depth.get("response_length_policy"))
    has_silence_policy = bool(config.persona_depth.get("silence_policy"))

    passed = has_length_policy and has_silence_policy

    return CheckResult(
        check_id="QUALITY-003",
        title="回应分寸设计",
        passed=passed,
        severity=Severity.WARNING,
        detail=(
            f"已配置回应长度策略与沉默策略（情绪气质：{temperament or '未设定'}）。"
            if passed
            else "缺失回应分寸设计。"
            f"{'已配置长度策略。' if has_length_policy else '缺失长度策略——'}"
            f"{'已配置沉默策略。' if has_silence_policy else '缺失沉默策略。'}"
            "关键洞察：模型可以给出更长、更完整的回答，但'陪伴'有时只需要"
            "简短接话、表情或沉默。过强的功能堆叠甚至可能破坏原本的角色感。"
        ),
        reference=(
            "硅基引力《Fuzozo近30万个订单之后》：模型可以给出更长、更完整的回答，"
            "但'陪伴'有时只需要简短接话、表情或沉默；"
            "过强的功能堆叠甚至可能破坏原本的角色感"
        ),
        evidence={
            "emotional_temperament": temperament,
            "has_length_policy": has_length_policy,
            "has_silence_policy": has_silence_policy,
        },
    )


def check_relationship_progression(config: AuditConfig) -> CheckResult:
    """检查关系推进机制。

    "养"是陪伴产品的核心动词。关系需要随时间变化，
    但变化必须由已有经历解释，而不是随机漂移。
    """
    has_progression = bool(config.persona_depth.get("relationship_stage"))
    has_growth_curve = bool(config.persona_depth.get("growth_curve"))

    passed = has_progression and has_growth_curve

    return CheckResult(
        check_id="QUALITY-004",
        title="关系推进机制",
        passed=passed,
        severity=Severity.WARNING,
        detail=(
            "已配置关系阶段与成长曲线。"
            if passed
            else f"缺失关系推进机制。"
            f"{'已配置关系阶段。' if has_progression else '缺失关系阶段定义——'}"
            f"{'已配置成长曲线。' if has_growth_curve else '缺失成长曲线。'}"
            "芙崽的核心设计藏在'养'字里：借助多模态情感模型、记忆系统和养成系统，"
            "使回应随着用户经历而变化。但关键约束是："
            "变化能否由已有经历和当前情境解释，是否仍符合角色的知识范围与行为约束。"
        ),
        reference=(
            "EMNLP 2026：保持一致也允许有依据的变化——角色可以因为新证据改变判断、"
            "因为共同经历调整关系；需要检查的是变化能否由已有经历解释；"
            "机械地重复设定，同样难以支持自然的长期互动；"
            "硅基引力：芙崽真正的产品设计藏在'养'字里"
        ),
        evidence={
            "has_relationship_stage": has_progression,
            "has_growth_curve": has_growth_curve,
        },
    )
