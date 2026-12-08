# LLM 客户端适配层。
#
# 内置规则驱动的假客户端，用于离线演示与测试。
# 真实使用时请实现 LLMClient 协议（见 models.py），例如接 Ollama + MiniCPM5-2B。

from ..models import LLMClient, RuleBasedClient

__all__ = ["LLMClient", "RuleBasedClient"]
