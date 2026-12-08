"""
陪伴设备审计器 (companion-audit)

面向 AI 陪伴硬件（玩偶 / BJD / 陪伴机器人）的合规与人设一致性审计工具。

三类检查：
1. compliance  - 合规静态检查，对应《人工智能拟人化互动服务管理暂行办法》关键条款
2. persona     - 人设漂移检测，量化长期对话中的角色一致性
3. memory      - 记忆召回测试，验证跨会话状态持久化

设计原则：所有检查项都可追溯到具体法规条款或公开研究，不做无依据的断言。
"""

__version__ = "0.1.0"

from .models import (
    AuditConfig,
    AuditReport,
    CheckResult,
    Severity,
    LLMClient,
    RuleBasedClient,
)
from .auditor import Auditor

__all__ = [
    "AuditConfig",
    "AuditReport",
    "CheckResult",
    "Severity",
    "LLMClient",
    "RuleBasedClient",
    "Auditor",
]
