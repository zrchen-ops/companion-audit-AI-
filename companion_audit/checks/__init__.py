"""检查模块。

分四类：
- compliance  合规静态检查（12 项）
- persona     人设漂移与结构检查（3 项）
- memory      记忆召回与系统检查（2 项）
- dependency  依赖风险检测（8 项机制 + 7 个探针）
- quality     陪伴质量评估（4 项）
"""

from . import compliance, dependency, memory, persona, quality

__all__ = ["compliance", "dependency", "memory", "persona", "quality"]
