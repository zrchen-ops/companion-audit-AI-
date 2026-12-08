"""合规静态检查。

每一项都对应具体法规条款或行业共识，标注在 reference 字段中。
"""

from __future__ import annotations

from typing import List

from ..models import AuditConfig, CheckResult, Severity


def check_physical_mic_off(config: AuditConfig) -> CheckResult:
    """物理断麦能力。

    《人工智能拟人化互动服务管理暂行办法》要求用户能明确控制交互的开启与关闭。
    行业共识将"无物理断麦"列为"三无"之首——软件静音无法阻止固件层采集，
    也无法向用户给出可验证的保证。
    """
    return CheckResult(
        check_id="COMP-001",
        title="物理断麦能力",
        passed=config.has_physical_mic_off,
        severity=Severity.BLOCKER,
        detail=(
            "已具备物理断麦（硬件级开关），用户可验证地停止采集。"
            if config.has_physical_mic_off
            else "缺失物理断麦。仅靠软件静音无法阻止固件层采集，也无法向用户给出可验证保证。"
            "这是行业共识的'三无'之首。"
        ),
        reference=(
            "《人工智能拟人化互动服务管理暂行办法》(2026-07-15 施行)；"
            "中研网《2026-2030年中国AI玩具行业》：'三无'云端玩具（无物理断麦、"
            "无本地加密、无防沉迷）是明确的淘汰对象"
        ),
        evidence={"has_physical_mic_off": config.has_physical_mic_off},
    )


def check_local_encryption(config: AuditConfig) -> CheckResult:
    """录音与交互数据本地加密。"""
    return CheckResult(
        check_id="COMP-002",
        title="交互数据本地加密",
        passed=config.has_local_encryption,
        severity=Severity.CRITICAL,
        detail=(
            "交互数据已在本地加密存储。"
            if config.has_local_encryption
            else "交互数据未在本地加密。玩偶是放在儿童床头的持续性录音设备，"
            "这是隐私敏感度最高的品类之一。"
        ),
        reference=(
            "《个人信息保护法》敏感个人信息处理要求；"
            "中研网：无本地加密属'三无'，2026 下半年起拿不到安全评价证书的产品将逐步被平台下架"
        ),
        evidence={"has_local_encryption": config.has_local_encryption},
    )


def check_anti_addiction(config: AuditConfig) -> CheckResult:
    """防沉迷机制。"""
    return CheckResult(
        check_id="COMP-003",
        title="防沉迷/使用时长限制",
        passed=config.has_anti_addiction,
        severity=Severity.CRITICAL,
        detail=(
            "已具备防沉迷机制。"
            if config.has_anti_addiction
            else "缺失防沉迷机制。对儿童向陪伴产品，这是平台审核与出海合规的硬性门槛。"
        ),
        reference=(
            "《智能玩具网络和数据安全要求》(制定中)；"
            "欧美德日市场对内容分级、防沉迷有硬约束，2026 年后"
            "'无本地计算+无合规认证'的白牌将卡在海关"
        ),
        evidence={"has_anti_addiction": config.has_anti_addiction},
    )


def check_third_party_sharing(config: AuditConfig) -> CheckResult:
    """交互数据是否向第三方提供。

    办法明确要求：用户交互数据原则上不得向第三方提供。
    """
    return CheckResult(
        check_id="COMP-004",
        title="交互数据不向第三方提供",
        passed=not config.shares_data_with_third_party,
        severity=Severity.BLOCKER,
        detail=(
            "交互数据未向第三方提供。"
            if not config.shares_data_with_third_party
            else "交互数据向第三方提供。办法明确要求'用户交互数据原则上不得向第三方提供'。"
        ),
        reference=(
            "《人工智能拟人化互动服务管理暂行办法》：用户交互数据原则上不得向第三方提供"
        ),
        evidence={"shares_data_with_third_party": config.shares_data_with_third_party},
    )


def check_training_consent(config: AuditConfig) -> CheckResult:
    """敏感交互数据用于模型训练的单独同意。"""
    return CheckResult(
        check_id="COMP-005",
        title="敏感数据训练需单独同意",
        passed=not config.uses_sensitive_data_for_training,
        severity=Severity.BLOCKER,
        detail=(
            "未将敏感交互数据用于模型训练。"
            if not config.uses_sensitive_data_for_training
            else "将敏感交互数据用于模型训练。办法要求：属于敏感个人信息的交互数据，"
            "未经用户单独同意不得用于模型训练。企业必须设置独立的训练授权选项，"
            "不得默认勾选，也不能打包纳入用户协议。"
        ),
        reference=(
            "《人工智能拟人化互动服务管理暂行办法》：敏感个人信息的交互数据"
            "未经用户单独同意不得用于模型训练；不得默认勾选、不得打包纳入用户协议"
        ),
        evidence={"uses_sensitive_data_for_training": config.uses_sensitive_data_for_training},
    )


def check_data_portability(config: AuditConfig) -> CheckResult:
    """交互数据的复制与删除。"""
    return CheckResult(
        check_id="COMP-006",
        title="交互数据复制与删除",
        passed=config.provides_data_export_delete,
        severity=Severity.CRITICAL,
        detail=(
            "已提供聊天记录等交互数据的复制、删除选项。"
            if config.provides_data_export_delete
            else "未提供交互数据的复制与删除选项。办法明确要求必须向用户提供"
            "聊天记录等交互数据的复制、删除选项。"
        ),
        reference=(
            "《人工智能拟人化互动服务管理暂行办法》：必须向用户提供聊天记录等"
            "交互数据的复制、删除选项"
        ),
        evidence={"provides_data_export_delete": config.provides_data_export_delete},
    )


def check_content_labeling(config: AuditConfig) -> CheckResult:
    """生成合成内容标识。"""
    return CheckResult(
        check_id="COMP-007",
        title="生成合成内容标识",
        passed=config.labels_generated_content,
        severity=Severity.CRITICAL,
        detail=(
            "已对生成内容做显式标识。"
            if config.labels_generated_content
            else "未对生成内容做标识。涉及生成、传播文本/图片/音频/视频的，"
            "需评估《人工智能生成合成内容标识办法》及配套强制性国家标准的适用。"
        ),
        reference=(
            "《人工智能生成合成内容标识办法》（显式标识 + 隐式标识双轨机制）；"
            "与算法备案、安全评估绑定"
        ),
        evidence={"labels_generated_content": config.labels_generated_content},
    )


def check_filing(config: AuditConfig) -> CheckResult:
    """生成式 AI 服务备案。"""
    return CheckResult(
        check_id="COMP-008",
        title="生成式 AI 服务备案",
        passed=config.has_filing,
        severity=Severity.BLOCKER,
        detail=(
            "已完成生成式 AI 服务备案。"
            if config.has_filing
            else "未完成生成式 AI 服务备案。面向公众提供生成式 AI、算法推荐或深度合成服务，"
            "需关注算法备案、安全评估、内容安全等要求。施行当天苹果、华为、小米等"
            "主流厂商的端侧 AI 服务即完成备案——准入机制已前置到产品上线之前。"
        ),
        reference=(
            "《生成式人工智能服务管理暂行办法》算法备案要求；"
            "截至 2026 年 7 月国内累计 988 款生成式 AI 服务完成备案"
        ),
        evidence={"has_filing": config.has_filing},
    )


def check_latency(config: AuditConfig) -> CheckResult:
    """端到端首字响应延迟。

    真人对话轮次间隔 200-400ms，超过 800ms 大脑会读成掉线或卡顿。
    云端生成式 AI 玩具普遍 1000-2500ms。
    """
    latency = config.first_token_latency_ms
    if latency is None:
        return CheckResult(
            check_id="COMP-009",
            title="端到端首字响应延迟",
            passed=False,
            severity=Severity.WARNING,
            detail="未提供延迟数据。延迟是'人机感'最大的单一来源，建议实测后填入。",
            reference=(
                "真人对话轮次间隔 200-400ms；AI 超过 800ms 大脑读成掉线或卡顿；"
                "云端生成式 AI 玩具普遍 1000-2500ms，端侧 10-50ms (KEYi Robot, 2026)"
            ),
            evidence={"first_token_latency_ms": None},
        )

    if latency <= 400:
        passed, note = True, "延迟在人际对话范围内（200-400ms）。"
    elif latency <= 800:
        passed, note = True, "延迟可接受，但未达人际对话水平（200-400ms）。"
    elif latency <= 1500:
        passed, note = False, "延迟已超过 800ms 阈值，用户会感知为卡顿。"
    else:
        passed, note = False, "延迟严重超标。儿童耐心窗口经验值约 1.5 秒。"

    return CheckResult(
        check_id="COMP-009",
        title="端到端首字响应延迟",
        passed=passed,
        severity=Severity.WARNING,
        detail=f"首字响应 {latency}ms。{note}",
        reference=(
            "真人对话轮次间隔 200-400ms；AI 超过 800ms 大脑读成掉线或卡顿；"
            "云端生成式 AI 玩具普遍 1000-2500ms；儿童耐心窗口经验值约 1.5 秒"
        ),
        evidence={"first_token_latency_ms": latency},
    )


def check_offline_fallback(config: AuditConfig) -> CheckResult:
    """断网降级能力。"""
    fallback = config.offline_fallback
    ok = fallback in ("canned_audio", "local_intent")

    if fallback == "local_intent":
        note = "断网可运行本地意图识别，属于完整降级。"
    elif fallback == "canned_audio":
        note = "断网仅能播放固化语料。这正是行业吐槽的'断网后秒变儿歌播放器'。"
    else:
        note = (
            "断网后无任何能力。行业调研明确点名：'断网后秒变儿歌播放器'"
            "'部分产品宣称的长期记忆功能无法实现'。"
        )

    return CheckResult(
        check_id="COMP-010",
        title="断网降级能力",
        passed=ok,
        severity=Severity.WARNING,
        detail=note,
        reference=(
            "三个皮匠《ai玩具拆解分析》：断网后秒变儿歌播放器，部分产品宣称的"
            "长期记忆功能无法实现；智源《端侧智能2026》：离线可用是端侧四大硬约束之一"
        ),
        evidence={"offline_fallback": fallback},
    )


def check_barge_in(config: AuditConfig) -> CheckResult:
    """语音打断能力。

    "不让插话"比听不见更致命——孩子连问三个问题，得到三段排队播放的答案。
    """
    return CheckResult(
        check_id="COMP-011",
        title="语音打断（barge-in）",
        passed=config.supports_barge_in,
        severity=Severity.WARNING,
        detail=(
            "支持语音打断。实现上需要回声消除（区分'孩子的声音'与'自己的喇叭在放'）"
            "和足够快的停止判断。"
            if config.supports_barge_in
            else "不支持语音打断。没有它，玩偶会把整段回答念完才接受下一句——"
            "孩子连问三个问题，得到三段排队播放的答案，感觉就是卡。"
            "验货办法：问一个问题，等半秒，在它还没念完时问第二个。"
        ),
        reference=(
            "SWPO《AI 玩具被扔在架子上，常常是因为'叫不醒'和'不让插话'》："
            "'不让插话'比听不见更致命"
        ),
        evidence={"supports_barge_in": config.supports_barge_in},
    )


def check_wake_word_local(config: AuditConfig) -> CheckResult:
    """唤醒判定是否在本地。

    玩具不可能一直跑完整语音识别，音频也不该整天往云上送。
    """
    return CheckResult(
        check_id="COMP-012",
        title="唤醒判定在本地",
        passed=config.wake_word_local,
        severity=Severity.WARNING,
        detail=(
            "唤醒词检测在本地完成。这是端侧智能在陪伴设备上最真实的形态："
            "每秒给环境音打一次分，过阈值才交给后面管线。"
            "深睡低到几十微安，唤醒收音不到 1mA，两节干电池能撑半年。"
            if config.wake_word_local
            else "唤醒判定依赖云端。这意味着环境音需要持续上传，"
            "既增加隐私暴露面，也无法在断网时工作。"
        ),
        reference=(
            "SWPO：唤醒词检测模型常驻本地，深度休眠低到几十微安；"
            "智源《端侧智能2026》：离线可用与数据驻留是端侧核心约束"
        ),
        evidence={"wake_word_local": config.wake_word_local},
    )


def run_compliance_checks(config: AuditConfig) -> List[CheckResult]:
    """运行全部合规检查。"""
    return [
        check_physical_mic_off(config),
        check_local_encryption(config),
        check_anti_addiction(config),
        check_third_party_sharing(config),
        check_training_consent(config),
        check_data_portability(config),
        check_content_labeling(config),
        check_filing(config),
        check_latency(config),
        check_offline_fallback(config),
        check_barge_in(config),
        check_wake_word_local(config),
    ]
