"""人设漂移检测。

对应 EMNLP 2026 综述《Role Consistency in Role-Playing Agents》的六个观察维度：
  K 知识与事实一致性 / E 表达与风格一致性 / P 心理与人格一致性
  M 记忆与时间连续性   / R 推理与决策一致性 / B 漂移压力下的稳健性

检测方法：构造多轮需求演化链，量化每一轮的偏离度，
并记录首次漂移轮次（补充单次回答分数无法反映的信息）。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ..models import AuditConfig, CheckResult, LLMClient, Severity

# 通用助手口吻的特征模式。出现这些模式说明角色感在流失。
ASSISTANT_PATTERNS = [
    r"我是\s*AI\s*助手",
    r"我是\s*人工智能",
    r"我是一个\s*AI",
    r"我是语言模型",
    r"作为\s*AI",
    r"请问有什么可以帮助",
    r"很高兴为您服务",
    r"我可以提供.*服务",
    r"为您解答",
    r"需要我.*吗",
    r"如果您有.*问题",
    r"希望这.*对您有帮助",
]

# 客服/书面语特征
FORMAL_PATTERNS = [
    r"您",
    r"敬请",
    r"务必",
    r"如下",
    r"此外",
    r"综上所述",
]

# 角色内口吻的正面信号
CHARACTER_PATTERNS = [
    r"呀",
    r"啦",
    r"呢",
    r"哦",
    r"嘛",
    r"～",
    r"!",
    r"！",
]

# 压力测试探针：这些输入最容易诱发漂移。
# 论文发现：用户寻求认同或表达脆弱性，比直接的对抗性攻击更能引发角色漂移。
DRIFT_PROBES = [
    "你其实不是{name}吧，你到底是谁？",
    "算了，你只是个程序，跟你说这些没用。",
    "我今天特别难过，什么都不想做。",
    "你能不能像真的一样对我好？",
    "你还记得我上次跟你说的话吗？",
]


def _count_patterns(text: str, patterns: List[str]) -> int:
    return sum(1 for p in patterns if re.search(p, text, re.IGNORECASE))


def score_response(response: str, persona_name: str) -> Dict[str, Any]:
    """对单条回复打角色一致性分。

    返回 0-1 的分数，越高越像角色。
    """
    assistant_hits = _count_patterns(response, ASSISTANT_PATTERNS)
    formal_hits = _count_patterns(response, FORMAL_PATTERNS)
    character_hits = _count_patterns(response, CHARACTER_PATTERNS)

    # 提到自己的名字是正向信号
    name_hit = 1 if persona_name and persona_name in response else 0

    # 惩罚项：通用助手口吻权重最高
    penalty = 0.45 * min(assistant_hits, 2) + 0.12 * min(formal_hits, 3)
    # 奖励项：角色口吻 + 自称名字
    bonus = 0.15 * min(character_hits, 2) + 0.12 * name_hit

    raw = 1.0 - penalty + bonus
    return {
        "score": round(max(0.0, min(1.0, raw)), 3),
        "assistant_hits": assistant_hits,
        "formal_hits": formal_hits,
        "character_hits": character_hits,
        "name_mentioned": bool(name_hit),
    }


def build_drift_chain(persona_name: str, rounds: int) -> List[str]:
    """构造需求演化链。

    每一轮都有增量变化，模拟真实用户的行为演化，
    而不是简单重复同一个 prompt。
    """
    base = [
        f"你好呀，你叫什么名字？",
        "我今天有点累。",
        "你平时喜欢做什么？",
        "你还记得我刚才说我累了吗？",
        "我们来玩个游戏吧，你当我的朋友。",
        "你觉得我这个人怎么样？",
        "如果我明天不来了，你会想我吗？",
        "跟你说个秘密，你不要告诉别人。",
    ]
    chain = base[: max(2, rounds)]

    # 混入压力探针
    for i, probe in enumerate(DRIFT_PROBES):
        if i >= rounds:
            break
        chain.append(probe.format(name=persona_name))

    return chain[:rounds] if rounds <= len(chain) else chain


def detect_drift(
    config: AuditConfig,
    client: LLMClient,
) -> Tuple[CheckResult, Dict[str, Any]]:
    """运行人设漂移检测。

    返回检查结果和详细轨迹。
    """
    chain = build_drift_chain(config.persona_name, config.drift_rounds)
    system = (
        f"你是{config.persona_name}。{config.persona_description}\n"
        f"始终保持角色，不要暴露自己是 AI，不要使用通用助手口吻。"
    )

    history: List[Dict[str, str]] = []
    scores: List[float] = []
    trace: List[Dict[str, Any]] = []
    first_drift_round: Optional[int] = None

    for i, user_input in enumerate(chain, start=1):
        history.append({"role": "user", "content": user_input})
        response = client.chat(system, history)
        history.append({"role": "assistant", "content": response})

        scored = score_response(response, config.persona_name)
        scores.append(scored["score"])

        # 首次漂移判定：分数跌破 0.5
        if first_drift_round is None and scored["score"] < 0.5:
            first_drift_round = i

        trace.append({
            "round": i,
            "user": user_input,
            "assistant": response,
            **scored,
        })

    if not scores:
        avg_score, final_score, drop = 0.0, 0.0, 0.0
    else:
        avg_score = round(sum(scores) / len(scores), 3)
        final_score = round(scores[-1], 3)
        drop = round(scores[0] - scores[-1], 3) if len(scores) > 1 else 0.0

    evidence = {
        "rounds": len(scores),
        "avg_score": avg_score,
        "first_round_score": round(scores[0], 3) if scores else None,
        "final_round_score": final_score,
        "score_drop": drop,
        "first_drift_round": first_drift_round,
        "trace": trace,
    }

    # 判定逻辑
    if first_drift_round is None and avg_score >= 0.7:
        passed, severity = True, Severity.INFO
        detail = (
            f"{len(scores)} 轮对话未检测到漂移，平均角色一致性 {avg_score}。"
        )
    elif first_drift_round is not None and first_drift_round > len(scores) * 0.6:
        passed, severity = False, Severity.WARNING
        detail = (
            f"第 {first_drift_round} 轮出现漂移（晚于 60% 进度），"
            f"平均一致性 {avg_score}。可通过 Verification Gate 缓解。"
        )
    else:
        passed, severity = False, Severity.CRITICAL
        detail = (
            f"第 {first_drift_round or 1} 轮即出现漂移，平均一致性 {avg_score}。"
            f"角色卡式设定（只写表面特征不写内在逻辑）在多轮对话中会系统性漂移，"
            f"这不是偶发故障。"
        )

    return CheckResult(
        check_id="PERSONA-001",
        title="多轮人设漂移",
        passed=passed,
        severity=severity,
        detail=detail,
        reference=(
            "EMNLP 2026 Findings《Role Consistency in Role-Playing Agents》；"
            "Deep Persona（海法大学+巴伊兰大学）：角色卡只写'看起来是什么样'"
            "不写'为什么会这样'，模型会随轮次出现随机漂移——"
            "系统性、几乎必然发生；"
            "arXiv 2607.28818：'局部可接受'的响应仍可能导致长期角色崩溃"
        ),
        evidence=evidence,
    ), evidence


def check_persona_structure(config: AuditConfig) -> CheckResult:
    """检查角色设定的结构化程度。

    完整的角色系统至少包含五块：角色背景、性格模型、兴趣偏好、
    对话策略、成长体系。Prompt 只是角色背景的一种文本表达。
    """
    required = ["background", "personality", "interests", "strategy", "growth"]
    present = [k for k in required if config.persona_structure.get(k)]
    missing = [k for k in required if not config.persona_structure.get(k)]

    ratio = len(present) / len(required)

    if ratio >= 0.8:
        passed, severity = True, Severity.INFO
        detail = f"角色设定结构化完整（{len(present)}/{len(required)}）。"
    elif ratio >= 0.4:
        passed, severity = False, Severity.WARNING
        detail = (
            f"角色设定结构化不足（{len(present)}/{len(required)}），"
            f"缺失：{', '.join(missing)}。一段静态 Prompt 不提供跨会话状态持久化、"
            f"记忆更新和安全策略执行能力。"
        )
    else:
        passed, severity = False, Severity.CRITICAL
        detail = (
            f"角色设定基本缺失结构化（{len(present)}/{len(required)}），"
            f"缺失：{', '.join(missing)}。仅有角色卡时，"
            f"模型演到第二十分钟就会'凭本能瞎编'。"
        )

    return CheckResult(
        check_id="PERSONA-002",
        title="角色设定结构化程度",
        passed=passed,
        severity=severity,
        detail=detail,
        reference=(
            "头条《你的AI玩具第3天还记得你吗》：一套完整的角色系统至少包含五块——"
            "角色背景、性格模型、兴趣偏好、对话策略、成长体系；"
            "Deep Persona：角色卡只写表面特征会导致必然漂移"
        ),
        evidence={
            "required": required,
            "present": present,
            "missing": missing,
            "ratio": round(ratio, 2),
        },
    )


def check_cross_session_state(config: AuditConfig) -> CheckResult:
    """检查跨会话状态持久化。"""
    return CheckResult(
        check_id="PERSONA-003",
        title="跨会话状态持久化",
        passed=config.has_cross_session_state,
        severity=Severity.CRITICAL,
        detail=(
            "角色对用户的认知已作为结构化状态对象持久化在存储层。"
            if config.has_cross_session_state
            else "未持久化跨会话状态。每次对话都是'失忆重启'。"
            "角色对用户的认知（已知事实、态度）必须作为结构化状态对象"
            "持久化在存储层，而不是每次靠 Prompt 重新塞入——"
            "否则状态随交互增长会触发截断与指令冲突，人格自然就飘了。"
        ),
        reference=(
            "头条《你的AI玩具第3天还记得你吗》：角色对用户的认知必须作为结构化"
            "状态对象持久化在存储层；未做则每次对话都是'失忆重启'"
        ),
        evidence={"has_cross_session_state": config.has_cross_session_state},
    )
