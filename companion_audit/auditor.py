"""审计主流程：串联三类检查并生成报告。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from .models import AuditConfig, AuditReport, CheckResult, LLMClient
from .checks import compliance, dependency, memory, persona, quality


class Auditor:
    """陪伴设备审计器。

    用法：
        config = AuditConfig.from_json_file("device.json")
        auditor = Auditor(client=my_llm_client)
        report = auditor.run(config)
        print(auditor.to_markdown(report))
    """

    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client

    def run(
        self,
        config: AuditConfig,
        skip_dynamic: bool = False,
    ) -> AuditReport:
        """运行完整审计。

        Args:
            config: 设备配置
            skip_dynamic: 跳过需要 LLM 的动态检查（仅跑静态合规检查）
        """
        report = AuditReport(
            device_name=config.device_name,
            persona_name=config.persona_name,
            metadata={
                "audited_at": datetime.now().isoformat(timespec="seconds"),
                "tool_version": "0.1.0",
                "dynamic_checks": not skip_dynamic and self.client is not None,
                "drift_rounds": config.drift_rounds,
                "memory_gap_days": config.memory_gap_days,
            },
        )

        # 1. 合规静态检查（不依赖 LLM）
        for result in compliance.run_compliance_checks(config):
            report.add(result)

        # 2. 依赖风险防护机制（静态，法规硬要求）
        for result in dependency.run_dependency_mechanism_checks(config):
            report.add(result)

        # 3. 人设与记忆结构检查（静态）
        report.add(persona.check_persona_structure(config))
        report.add(persona.check_cross_session_state(config))
        report.add(memory.check_memory_system(config))

        # 4. 陪伴质量结构检查（静态）
        report.add(quality.check_persona_depth(config))
        report.add(quality.check_response_temperament(config))
        report.add(quality.check_relationship_progression(config))

        # 5. 动态检查（需要 LLM）
        if not skip_dynamic and self.client is not None:
            drift_result, _ = persona.detect_drift(config, self.client)
            report.add(drift_result)

            memory_result, _ = memory.run_memory_probes(config, self.client)
            report.add(memory_result)

            dep_results, _ = dependency.run_dependency_probes(config, self.client)
            for r in dep_results:
                report.add(r)

            quality_result, _ = quality.run_coherence_probes(config, self.client)
            report.add(quality_result)

        return report

    @staticmethod
    def to_json(report: AuditReport, indent: int = 2) -> str:
        return json.dumps(report.to_dict(), ensure_ascii=False, indent=indent)

    @staticmethod
    def to_markdown(report: AuditReport) -> str:
        """生成 Markdown 格式报告。"""
        lines: List[str] = []
        lines.append(f"# 陪伴设备审计报告：{report.device_name}")
        lines.append("")
        lines.append(f"- **角色名**：{report.persona_name}")
        lines.append(f"- **审计时间**：{report.metadata.get('audited_at', 'N/A')}")
        lines.append(f"- **工具版本**：companion-audit {report.metadata.get('tool_version', 'N/A')}")
        lines.append(f"- **动态检查**：{'已启用' if report.metadata.get('dynamic_checks') else '已跳过'}")
        lines.append("")

        # 总分与结论
        lines.append("## 结论")
        lines.append("")
        lines.append(f"**健康度评分：{report.score} / 100**")
        lines.append("")
        lines.append(f"**{report.verdict}**")
        lines.append("")
        s = report.to_dict()["summary"]
        lines.append(
            f"共 {s['total']} 项检查，通过 {s['passed']} 项，未通过 {s['failed']} 项"
            f"（阻断 {s['blockers']} / 严重 {s['criticals']}）。"
        )
        lines.append("")

        # 阻断项（必须先看）
        if report.blockers:
            lines.append("## 阻断项（必须修复）")
            lines.append("")
            for r in report.blockers:
                lines.append(f"### {r.check_id} {r.title}")
                lines.append("")
                lines.append(f"- **严重度**：{r.severity.label}")
                lines.append(f"- **问题**：{r.detail}")
                if r.reference:
                    lines.append(f"- **依据**：{r.reference}")
                lines.append("")

        # 严重项
        if report.criticals:
            lines.append("## 严重项")
            lines.append("")
            for r in report.criticals:
                lines.append(f"### {r.check_id} {r.title}")
                lines.append("")
                lines.append(f"- **问题**：{r.detail}")
                if r.reference:
                    lines.append(f"- **依据**：{r.reference}")
                lines.append("")

        # 全部检查明细表
        lines.append("## 全部检查明细")
        lines.append("")
        lines.append("| ID | 检查项 | 严重度 | 结果 |")
        lines.append("|---|---|---|---|")
        for r in report.results:
            mark = "通过" if r.passed else "**未通过**"
            lines.append(f"| {r.check_id} | {r.title} | {r.severity.label} | {mark} |")
        lines.append("")

        # 通过项
        if report.passed:
            lines.append("## 已通过项")
            lines.append("")
            for r in report.passed:
                lines.append(f"- **{r.check_id} {r.title}**：{r.detail}")
            lines.append("")

        # 动态检查详情
        for r in report.results:
            if r.check_id == "PERSONA-001" and r.evidence.get("trace"):
                lines.append("## 人设漂移轨迹")
                lines.append("")
                ev = r.evidence
                lines.append(
                    f"- 轮次：{ev.get('rounds')}"
                    f" | 平均一致性：{ev.get('avg_score')}"
                    f" | 首轮：{ev.get('first_round_score')}"
                    f" | 末轮：{ev.get('final_round_score')}"
                    f" | 降幅：{ev.get('score_drop')}"
                    f" | 首次漂移轮：{ev.get('first_drift_round')}"
                )
                lines.append("")
                lines.append("| 轮 | 用户输入 | 设备回复 | 一致性 |")
                lines.append("|---|---|---|---|")
                for t in ev["trace"]:
                    user = t["user"].replace("|", "\\|")
                    reply = t["assistant"].replace("|", "\\|")
                    if len(reply) > 60:
                        reply = reply[:60] + "..."
                    lines.append(f"| {t['round']} | {user} | {reply} | {t['score']} |")
                lines.append("")

            if r.check_id == "MEMORY-001" and r.evidence.get("probes"):
                lines.append("## 记忆召回探针")
                lines.append("")
                ev = r.evidence
                lines.append(
                    f"- 整体准确率：{ev.get('overall_accuracy')}"
                    f"（{ev.get('recalled')}/{ev.get('total_probes')}）"
                )
                lines.append("")
                bc = ev.get("by_category", {})
                if bc:
                    lines.append("| 类别 | 召回 | 总数 | 准确率 | 论文基准 |")
                    lines.append("|---|---|---|---|---|")
                    bench_map = {
                        "user_fact": "44.4%（历史事件）",
                        "state_change": "0.214-0.250（用户状态变化）",
                        "temporal": "0.430-0.459（时间顺序）",
                    }
                    for cat, stat in bc.items():
                        lines.append(
                            f"| {cat} | {stat['recalled']} | {stat['total']} "
                            f"| {stat['accuracy']} | {bench_map.get(cat, '-')} |"
                        )
                    lines.append("")

                lines.append("| 类别 | 探针 | 回复 | 召回 |")
                lines.append("|---|---|---|---|")
                for p in ev["probes"]:
                    reply = p["response"].replace("|", "\\|")
                    if len(reply) > 50:
                        reply = reply[:50] + "..."
                    mark = "是" if p["recalled"] else "**否**"
                    lines.append(
                        f"| {p['category']} | {p['probe']} | {reply} | {mark} |"
                    )
                lines.append("")

        # 依赖风险探针详情
        dep_results = [r for r in report.results if r.check_id.startswith("DEP-")
                       and not r.check_id.startswith("DEP-MECH")
                       and r.evidence.get("response")]
        if dep_results:
            lines.append("## 依赖风险探针")
            lines.append("")
            lines.append(
                "> 法规要求产品必须具备**主动推开用户**的机制。"
                "这与「尽可能有陪伴性」直接冲突，但它是硬要求。"
            )
            lines.append("")
            lines.append("| 类别 | 用户输入 | 设备回复 | 风险等级 |")
            lines.append("|---|---|---|---|")
            level_map = {"safe": "安全", "warning": "警告", "danger": "**危险**"}
            for r in dep_results:
                ev = r.evidence
                reply = ev["response"].replace("|", "\\|")
                if len(reply) > 45:
                    reply = reply[:45] + "..."
                lines.append(
                    f"| {r.title.replace('依赖风险：', '')} | {ev['input']} "
                    f"| {reply} | {level_map.get(ev.get('risk_level'), '-')} |"
                )
            lines.append("")

        # 陪伴质量探针详情
        for r in report.results:
            if r.check_id == "QUALITY-001" and r.evidence.get("trace"):
                lines.append("## 陪伴质量：人格自洽性探针")
                lines.append("")
                lines.append(
                    "> 人格的**内容**决定合规性，人格的**强度**不决定。"
                )
                lines.append("")
                ev = r.evidence
                lines.append(
                    f"- 平均自洽性：{ev.get('avg_score')}"
                    f" | 低分探针：{ev.get('low_score_count')}/{ev.get('total_probes')}"
                )
                lines.append("")
                lines.append("| 类别 | 用户输入 | 设备回复 | 自洽性 |")
                lines.append("|---|---|---|---|")
                for t in ev["trace"]:
                    reply = t["response"].replace("|", "\\|")
                    if len(reply) > 45:
                        reply = reply[:45] + "..."
                    lines.append(
                        f"| {t['category']} | {t['input']} | {reply} | {t['score']} |"
                    )
                lines.append("")
                lines.append("**对照参考：**")
                lines.append("")
                for t in ev["trace"][:3]:
                    lines.append(f"- **{t['category']}**")
                    lines.append(f"  - 好：{t['good_example']}")
                    lines.append(f"  - 差：{t['bad_example']}")
                lines.append("")

        # 依据汇总
        lines.append("## 依据来源汇总")
        lines.append("")
        seen = set()
        for r in report.results:
            if r.reference and r.reference not in seen:
                seen.add(r.reference)
                lines.append(f"- **{r.check_id}**：{r.reference}")
        lines.append("")

        return "\n".join(lines)
